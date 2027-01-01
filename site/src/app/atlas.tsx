"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ACTION_LABEL,
  JURISDICTION_LABEL,
  QUALITY_AREAS,
  RATING_COLOUR,
  RATING_LABEL,
  copySaved,
  fmtDate,
  fmtMonth,
  loadAtlas,
  loadSuburbs,
  recordsReach,
  registerStale,
  suspensionPeriod,
  type Action,
  type Atlas as AtlasData,
  type Service,
  type State,
  type Suburb,
} from "@/lib/data";
import { CORRECTIONS_EMAIL, STARTINGBLOCKS } from "@/lib/config";

const EMBER = "232, 131, 58";
const CHALK = "239, 236, 230";
const INTRO = 2.6; // seconds
const SUBURB_K = 0.09; // zoom (px per 100 m) at which suburb outlines load
const LABEL_K = 0.55; // zoom at which suburb names show
const CELL = 60; // spatial grid cell, in 100 m units
const MD = 768; // Tailwind md breakpoint: below it the layout is the phone layout
const TOP_BAR = 150; // phones: space above the map until the title, search and toolbar are measured
const AIM = 14; // keyboard: radius of the aiming mark, and how near a service must be for Enter to open it

type Mode = "enforcement" | "rating";
type Camera = { cx: number; cy: number; k: number };
type Filter = { centre: boolean; fdc: boolean; flaggedOnly: boolean };

/** The ISO date one year before an ISO date. */
const yearBefore = (iso: string) => `${Number(iso.slice(0, 4)) - 1}${iso.slice(4)}`;

const ease = (t: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);
const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));

function bboxOf(rings: number[][]) {
  let x0 = Infinity,
    y0 = Infinity,
    x1 = -Infinity,
    y1 = -Infinity;
  for (const r of rings)
    for (let i = 0; i < r.length; i += 2) {
      x0 = Math.min(x0, r[i]!);
      x1 = Math.max(x1, r[i]!);
      y0 = Math.min(y0, r[i + 1]!);
      y1 = Math.max(y1, r[i + 1]!);
    }
  return { x0, y0, x1, y1 };
}

function inRings(rings: number[][], x: number, y: number) {
  let inside = false;
  for (const r of rings) {
    for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) {
      const xi = r[i]!,
        yi = r[i + 1]!,
        xj = r[j]!,
        yj = r[j + 1]!;
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
    }
  }
  return inside;
}

function visible(s: Service, f: Filter) {
  if (s.fdc ? !f.fdc : !f.centre) return false;
  if (f.flaggedOnly && s.a === 0) return false;
  return true;
}

const byName = new Intl.Collator("en-AU");

/** Text as search compares it: no case, accents or marks, "Mary's" is "marys" and "&" is "and". */
const plain = (text: string) =>
  text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f'\u2018\u2019\u02bc\u2032\u00b4`]/g, "")
    .replaceAll("&", " and ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

const searchable = (s: Service) => ({
  s,
  name: plain(s.n ?? ""),
  sub: plain(s.sub),
  all: ` ${plain([s.n, s.sub, s.st, s.pc, s.se, s.pr, s.pn].join(" "))} `,
});

/**
 * What to look for, each found in any order. A word that a mark breaks up ("24/7") stays whole, and
 * so does one joined by "and" to a word of one or two letters ("C&K", "Kids & Co"). Between longer
 * words "and" is left out.
 */
function wordsOf(typed: string) {
  const parts = typed.replaceAll("&", " and ").split(/\s+/).map(plain).filter(Boolean);
  const words: string[] = [];
  let joined = false;
  parts.forEach((part, i) => {
    const [before, after] = [parts[i - 1], parts[i + 1]];
    if (part === "and" && before && after) joined = Math.min(before.length, after.length) <= 2;
    else {
      words.push(joined ? `${words.pop()} and ${part}` : part);
      joined = false;
    }
  });
  return words;
}

/** A word is found anywhere. A phrase or a single letter starts a word, and ends one if its last part is short. */
function holds(all: string, word: string) {
  if (word.length > 1 && !word.includes(" ")) return all.includes(word);
  return all.includes(/(^| )..?$/.test(word) ? ` ${word} ` : ` ${word}`);
}

/** How well a service matches what was typed: 0 is best, -1 is no match. */
function matchRank({ s, name, sub, all }: ReturnType<typeof searchable>, q: string, words: string[]) {
  // An approval number, with or without its hyphen.
  if (/^(se|pr)[\d ]*\d$/.test(q)) {
    const number = q.replaceAll(" ", "");
    return [s.se, s.pr].some((n) => n?.toLowerCase().replace("-", "").startsWith(number)) ? 0 : -1;
  }
  if (!words.every((word) => holds(all, word))) return -1;
  if (s.pc === q) return 0;
  if (name.startsWith(q)) return 1;
  if (sub.startsWith(q)) return 2;
  if (name.includes(` ${q}`)) return 3;
  return name.includes(q) ? 4 : 5;
}

const RESULTS_SHOWN = 8;
const MORE_SHOWN = 20;
const NO_FILTER: Filter = { centre: true, fdc: true, flaggedOnly: false };

export function Atlas() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [data, setData] = useState<AtlasData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("enforcement");
  const [filter, setFilter] = useState<Filter>(NO_FILTER);
  const [hover, setHover] = useState<{ s?: Service; state?: State; x: number; y: number } | null>(null);
  const [selected, setSelected] = useState<Service | null>(null);
  const [focus, setFocus] = useState<string | null>(null); // state code in view
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(RESULTS_SHOWN);
  const [about, setAbout] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false); // phones: indicators and numbers fold away
  const headerRef = useRef<HTMLElement>(null);
  const toolbarRef = useRef<HTMLDivElement>(null);
  const topBar = useRef(TOP_BAR); // phones: bottom of the title, search and toolbar, measured
  const aim = useRef(false); // the map is being moved by keyboard: draw the mark that Enter opens
  const numbersRef = useRef<HTMLHeadingElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const resultsRef = useRef<HTMLUListElement>(null);

  // Mutable render state, read by the animation loop.
  const cam = useRef<Camera>({ cx: 0, cy: 0, k: 0.02 });
  const flight = useRef<{ from: Camera; to: Camera; t0: number; dur: number } | null>(null);
  const size = useRef({ w: 0, h: 0, dpr: 1 });
  const base = useRef<HTMLCanvasElement | null>(null);
  const dirty = useRef(true);
  const t0 = useRef(0);
  const suburbs = useRef<Record<string, Suburb[] | "loading">>({});
  const view = useRef({ mode, filter, selected, hoverIdx: -1, focus });
  view.current = { mode, filter, selected, hoverIdx: hover?.s?.i ?? -1, focus };

  useEffect(() => {
    loadAtlas().then(setData, (e: unknown) => setError(String(e)));
  }, []);

  const bounds = useMemo(() => {
    if (!data) return null;
    return bboxOf(data.states.flatMap((s) => s.rings));
  }, [data]);
  const stateBoxes = useMemo(() => Object.fromEntries((data?.states ?? []).map((s) => [s.code, bboxOf(s.rings)])), [data]);

  const grid = useMemo(() => {
    const g = new Map<string, Service[]>();
    for (const s of data?.services ?? []) {
      const key = `${Math.floor(s.x / CELL)},${Math.floor(s.y / CELL)}`;
      const cell = g.get(key);
      if (cell) cell.push(s);
      else g.set(key, [s]);
    }
    return g;
  }, [data]);

  const byProvider = useMemo(() => {
    const m = new Map<string, Service[]>();
    for (const s of data?.services ?? []) {
      if (!s.pr) continue;
      const list = m.get(s.pr);
      if (list) list.push(s);
      else m.set(s.pr, [s]);
    }
    return m;
  }, [data]);

  const fitCamera = useCallback(
    (b: { x0: number; y0: number; x1: number; y1: number }, pad = 1.12): Camera => {
      const { w, h } = size.current;
      const wide = w >= MD;
      const panel = wide ? 380 : 0; // the left panel on wide screens
      const top = wide ? 0 : topBar.current; // the title, search and toolbar on phones
      const k = Math.min((w - panel) / ((b.x1 - b.x0) * pad), (h - top) / ((b.y1 - b.y0) * pad));
      return { cx: (b.x0 + b.x1) / 2 - panel / 2 / k, cy: (b.y0 + b.y1) / 2 - top / 2 / k, k };
    },
    [],
  );

  const flyTo = useCallback((to: Camera, dur = 0.9) => {
    flight.current = { from: { ...cam.current }, to, t0: performance.now(), dur };
  }, []);

  const toScreen = (x: number, y: number) => {
    const { w, h } = size.current;
    const c = cam.current;
    return [(x - c.cx) * c.k + w / 2, (y - c.cy) * c.k + h / 2] as const;
  };
  const toWorld = (sx: number, sy: number) => {
    const { w, h } = size.current;
    const c = cam.current;
    return [(sx - w / 2) / c.k + c.cx, (sy - h / 2) / c.k + c.cy] as const;
  };

  const nodeRadius = (k: number) => clamp(0.9 + k * 3.2, 1.1, 6);

  // The middle of the part of the map the panels leave clear: where a searched service lands, and
  // where the keyboard aims. Wide: between the left panel and the record panel when one is open.
  // Phone: below the title bar, and above the record's bottom sheet when one is open.
  const clearPoint = (record: boolean) => {
    const { w, h } = size.current;
    const bar = topBar.current;
    if (w >= MD) return [(380 + w - (record ? 400 : 0)) / 2, h / 2] as const;
    return [w / 2, record ? bar + Math.max(h * 0.38 - bar, 40) / 2 + 20 : (bar + h) / 2] as const;
  };
  const aimPoint = () => clearPoint(Boolean(view.current.selected));

  // Find the nearest visible service within 10 px of a screen point.
  const pick = useCallback(
    (sx: number, sy: number, px = 10): Service | null => {
      if (!data) return null;
      const [wx, wy] = toWorld(sx, sy);
      const r = px / cam.current.k;
      let best: Service | null = null;
      let bestD = r * r;
      for (let gx = Math.floor((wx - r) / CELL); gx <= Math.floor((wx + r) / CELL); gx++)
        for (let gy = Math.floor((wy - r) / CELL); gy <= Math.floor((wy + r) / CELL); gy++)
          for (const s of grid.get(`${gx},${gy}`) ?? []) {
            if (!visible(s, view.current.filter)) continue;
            const d = (s.x - wx) ** 2 + (s.y - wy) ** 2;
            if (d < bestD) {
              bestD = d;
              best = s;
            }
          }
      return best;
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data, grid],
  );

  const stateAt = useCallback(
    (sx: number, sy: number) => {
      if (!data) return null;
      const [wx, wy] = toWorld(sx, sy);
      return data.states.find((s) => inRings(s.rings, wx, wy)) ?? null;
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data],
  );

  // ---- Static layer: outlines, suburbs, nodes. Redrawn when the camera, mode or filters change.
  const drawBase = useCallback(
    (elapsed: number) => {
      if (!data) return;
      const { w, h, dpr } = size.current;
      const canvas = (base.current ??= document.createElement("canvas"));
      if (canvas.width !== Math.round(w * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      const ctx = canvas.getContext("2d")!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const c = cam.current;
      const intro = ease(elapsed / INTRO);
      const { mode, filter, focus } = view.current;

      const path = (ring: number[]) => {
        ctx.beginPath();
        for (let i = 0; i < ring.length; i += 2) {
          const x = (ring[i]! - c.cx) * c.k + w / 2;
          const y = (ring[i + 1]! - c.cy) * c.k + h / 2;
          if (i) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
        }
        ctx.closePath();
      };

      // Suburbs, for states in view, once zoomed in.
      const [vx0, vy0] = toWorld(0, 0);
      const [vx1, vy1] = toWorld(w, h);
      if (c.k >= SUBURB_K) {
        ctx.lineWidth = 0.6;
        for (const st of data.states) {
          const b = stateBoxes[st.code]!;
          if (b.x1 < vx0 || b.x0 > vx1 || b.y1 < vy0 || b.y0 > vy1) continue;
          const subs = suburbs.current[st.code];
          if (!subs) {
            suburbs.current[st.code] = "loading";
            loadSuburbs(st.code).then((s) => {
              suburbs.current[st.code] = s;
              dirty.current = true;
            });
            continue;
          }
          if (subs === "loading") continue;
          const fade = clamp((c.k - SUBURB_K) / SUBURB_K, 0, 1);
          for (const sub of subs) {
            ctx.strokeStyle = `rgba(${CHALK}, ${(sub.s ? 0.13 : 0.05) * fade})`;
            for (const ring of sub.rings) {
              path(ring);
              ctx.stroke();
            }
          }
          if (c.k >= LABEL_K) {
            ctx.font = `10px var(--font-mono-face), ui-monospace, monospace`;
            ctx.fillStyle = `rgba(${CHALK}, 0.55)`;
            ctx.textAlign = "center";
            const taken = new Set<string>();
            for (const sub of subs) {
              if (!sub.s) continue;
              const b2 = bboxOf(sub.rings.slice(0, 1));
              const [sx, sy] = toScreen((b2.x0 + b2.x1) / 2, (b2.y0 + b2.y1) / 2);
              if (sx < 0 || sy < 0 || sx > w || sy > h) continue;
              const cellKey = `${Math.floor(sx / 120)},${Math.floor(sy / 22)}`;
              if (taken.has(cellKey)) continue;
              taken.add(cellKey);
              ctx.fillText(sub.n.toUpperCase(), sx, sy - 10);
            }
          }
        }
      }

      // States.
      for (const st of data.states) {
        const dim = focus && focus !== st.code ? 0.45 : 1;
        ctx.fillStyle = `rgba(${CHALK}, ${0.018 * intro * dim})`;
        ctx.strokeStyle = `rgba(${CHALK}, ${(c.k >= SUBURB_K ? 0.3 : 0.42) * intro * dim})`;
        ctx.lineWidth = 1;
        for (const ring of st.rings) {
          path(ring);
          ctx.fill();
          ctx.stroke();
        }
      }

      // Nodes, revealed outward from the middle of the continent during the intro.
      const r = nodeRadius(c.k);
      const reveal = 400 + 32000 * intro;
      const mx = bounds ? (bounds.x0 + bounds.x1) / 2 : 0;
      const my = bounds ? (bounds.y0 + bounds.y1) / 2 : 0;
      const ordered = mode === "enforcement" ? [...data.services].sort((a, b) => a.a - b.a) : data.services;
      for (const s of ordered) {
        if (s.x < vx0 - 50 || s.x > vx1 + 50 || s.y < vy0 - 50 || s.y > vy1 + 50) continue;
        const d = Math.hypot(s.x - mx, s.y - my);
        if (d > reveal) continue;
        const appear = clamp((reveal - d) / 3000, 0, 1);
        const on = visible(s, filter);
        const [x, y] = toScreen(s.x, s.y);
        let alpha = on ? 1 : 0.07;
        if (focus && focus !== s.st) alpha *= 0.35;
        alpha *= appear;
        if (mode === "enforcement") {
          if (s.a > 0) {
            const strength = clamp(0.55 + Math.log2(1 + s.a) * 0.2, 0.55, 1);
            const rr = r + Math.min(2.5, Math.log2(1 + s.a) * 0.7);
            if (s.ak === 0) {
              // matched by name only: hollow ring, never a solid flag
              ctx.strokeStyle = `rgba(${EMBER}, ${alpha * strength})`;
              ctx.lineWidth = 1.2;
              ctx.beginPath();
              ctx.arc(x, y, rr, 0, Math.PI * 2);
              ctx.stroke();
            } else {
              ctx.fillStyle = `rgba(${EMBER}, ${alpha * strength})`;
              ctx.beginPath();
              ctx.arc(x, y, rr, 0, Math.PI * 2);
              ctx.fill();
            }
          } else {
            ctx.fillStyle = `rgba(${CHALK}, ${alpha * 0.4})`;
            ctx.fillRect(x - r * 0.7, y - r * 0.7, r * 1.4, r * 1.4);
          }
        } else {
          ctx.globalAlpha = alpha;
          ctx.fillStyle = RATING_COLOUR[s.r] ?? RATING_COLOUR[0]!;
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fill();
          ctx.globalAlpha = 1;
        }
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data, bounds, stateBoxes],
  );

  // ---- Main loop: camera flights, the static layer when dirty, and the live overlay on top.
  useEffect(() => {
    if (!data || !bounds) return;
    const canvas = canvasRef.current!;
    const ctx = canvas.getContext("2d")!;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      size.current = { w: rect.width, h: rect.height, dpr };
      // Phones: keep the map clear of the title, search and toolbar, whatever their height.
      const bar = toolbarRef.current?.getBoundingClientRect();
      if (bar && bar.bottom > 0) topBar.current = Math.round(bar.bottom - rect.top + 8);
      canvas.width = Math.round(rect.width * dpr);
      canvas.height = Math.round(rect.height * dpr);
      if (!flight.current && !view.current.focus) cam.current = fitCamera(bounds);
      dirty.current = true;
    };
    resize();
    cam.current = fitCamera(bounds);
    t0.current = performance.now() - (still ? INTRO * 1000 : 0);
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);
    if (headerRef.current) ro.observe(headerRef.current); // the title wraps differently once fonts load
    let frame = 0;

    const loop = (now: number) => {
      const elapsed = (now - t0.current) / 1000;
      const f = flight.current;
      if (f) {
        const p = ease((now - f.t0) / 1000 / (still ? 0.01 : f.dur));
        // zoom in log space so flights feel even
        const k = Math.exp(Math.log(f.from.k) + (Math.log(f.to.k) - Math.log(f.from.k)) * p);
        cam.current = { cx: f.from.cx + (f.to.cx - f.from.cx) * p, cy: f.from.cy + (f.to.cy - f.from.cy) * p, k };
        if (p >= 1) flight.current = null;
        dirty.current = true;
      }
      if (dirty.current || elapsed < INTRO + 0.1) {
        drawBase(elapsed);
        dirty.current = false;
      }
      const { w, h, dpr } = size.current;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (base.current) ctx.drawImage(base.current, 0, 0);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const c = cam.current;
      const r = nodeRadius(c.k);
      const { mode, filter, selected, hoverIdx } = view.current;

      // Pulses on services whose latest action was issued in the 12 months to the window end.
      if (mode === "enforcement" && elapsed > INTRO * 0.8 && !still) {
        const recentFrom = data.meta.window ? yearBefore(data.meta.window.end) : "9999";
        const [vx0, vy0] = toWorld(0, 0);
        const [vx1, vy1] = toWorld(w, h);
        for (const s of data.services) {
          if (!s.la || s.la < recentFrom || s.a === 0 || !visible(s, filter)) continue;
          if (s.x < vx0 || s.x > vx1 || s.y < vy0 || s.y > vy1) continue;
          const phase = ((now / 1000) * 0.45 + ((s.i * 0.618) % 1)) % 1;
          const [x, y] = toScreen(s.x, s.y);
          ctx.strokeStyle = `rgba(${EMBER}, ${0.5 * (1 - phase)})`;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.arc(x, y, r + 1 + phase * (6 + r * 2), 0, Math.PI * 2);
          ctx.stroke();
        }
      }

      // Network: the selected service's provider, every other service it holds.
      if (selected && selected.i >= 0) {
        const siblings = (selected.pr && byProvider.get(selected.pr)) || [];
        const [ax, ay] = toScreen(selected.x, selected.y);
        const travel = ((now / 1000) * 0.35) % 1;
        // Large providers hold hundreds of services: thin the lines so the network stays legible.
        const lineAlpha = 0.28 * Math.min(1, Math.sqrt(24 / Math.max(1, siblings.length)));
        const dotEvery = Math.max(1, Math.floor(siblings.length / 60));
        for (const [n, s] of siblings.entries()) {
          if (s === selected) continue;
          const [bx, by] = toScreen(s.x, s.y);
          const mx = (ax + bx) / 2;
          const my = (ay + by) / 2 - Math.hypot(bx - ax, by - ay) * 0.18;
          ctx.strokeStyle = `rgba(${EMBER}, ${lineAlpha})`;
          ctx.lineWidth = 0.8;
          ctx.beginPath();
          ctx.moveTo(ax, ay);
          ctx.quadraticCurveTo(mx, my, bx, by);
          ctx.stroke();
          if (!still && n % dotEvery === 0) {
            const t = (travel + (n * 0.137) % 1) % 1;
            const px = (1 - t) ** 2 * ax + 2 * (1 - t) * t * mx + t * t * bx;
            const py = (1 - t) ** 2 * ay + 2 * (1 - t) * t * my + t * t * by;
            ctx.fillStyle = `rgba(${EMBER}, 0.85)`;
            ctx.beginPath();
            ctx.arc(px, py, 1.4, 0, Math.PI * 2);
            ctx.fill();
          }
          ctx.strokeStyle = `rgba(${CHALK}, 0.7)`;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.arc(bx, by, r + 2, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.strokeStyle = `rgba(${CHALK}, 0.95)`;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(ax, ay, r + 5, 0, Math.PI * 2);
        ctx.stroke();
      }

      if (hoverIdx >= 0) {
        const s = data.services[hoverIdx]!;
        const [x, y] = toScreen(s.x, s.y);
        ctx.strokeStyle = `rgba(${CHALK}, 0.9)`;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(x, y, r + 4, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (aim.current) {
        const [x, y] = aimPoint();
        ctx.strokeStyle = `rgba(${CHALK}, 0.9)`;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(x, y, AIM, 0, Math.PI * 2);
        for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]] as const) {
          ctx.moveTo(x + dx * AIM, y + dy * AIM);
          ctx.lineTo(x + dx * (AIM + 8), y + dy * (AIM + 8));
        }
        ctx.stroke();
      }
      frame = requestAnimationFrame(loop);
    };
    frame = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(frame);
      ro.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, bounds, drawBase, fitCamera, byProvider]);

  useEffect(() => {
    dirty.current = true;
  }, [mode, filter, focus]);

  // Escape puts the hover card away without moving the pointer.
  useEffect(() => {
    const away = (e: KeyboardEvent) => e.key === "Escape" && setHover(null);
    window.addEventListener("keydown", away);
    return () => window.removeEventListener("keydown", away);
  }, []);

  // ---- Input: wheel zoom, drag pan, pinch, hover, click.
  const drag = useRef<{ x: number; y: number; moved: boolean; pointers: Map<number, { x: number; y: number }>; pinch?: number } | null>(null);

  const zoomAt = (sx: number, sy: number, factor: number) => {
    const [wx, wy] = toWorld(sx, sy);
    const c = cam.current;
    const k = clamp(c.k * factor, 0.004, 12);
    const { w, h } = size.current;
    cam.current = { k, cx: wx - (sx - w / 2) / k, cy: wy - (sy - h / 2) / k };
    flight.current = null;
    dirty.current = true;
  };

  const syncFocus = () => {
    if (!data) return;
    const c = cam.current;
    if (c.k < SUBURB_K * 0.8) {
      setFocus(null);
      return;
    }
    const centre = data.states.find((s) => inRings(s.rings, c.cx, c.cy));
    if (centre) setFocus(centre.code);
  };

  const onWheel = (e: React.WheelEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    zoomAt(e.clientX - rect.left, e.clientY - rect.top, Math.exp(-e.deltaY * 0.0015));
    syncFocus();
  };

  const onPointerDown = (e: React.PointerEvent) => {
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    const d = (drag.current ??= { x: e.clientX, y: e.clientY, moved: false, pointers: new Map() });
    d.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    d.x = e.clientX;
    d.y = e.clientY;
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;
    const d = drag.current;
    if (d && d.pointers.has(e.pointerId)) {
      d.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (d.pointers.size === 2) {
        const [p, q] = [...d.pointers.values()] as [{ x: number; y: number }, { x: number; y: number }];
        const dist = Math.hypot(p.x - q.x, p.y - q.y);
        if (d.pinch) zoomAt((p.x + q.x) / 2 - rect.left, (p.y + q.y) / 2 - rect.top, dist / d.pinch);
        d.pinch = dist;
        d.moved = true;
        return;
      }
      const dx = e.clientX - d.x;
      const dy = e.clientY - d.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
      if (d.moved) {
        const c = cam.current;
        cam.current = { ...c, cx: c.cx - dx / c.k, cy: c.cy - dy / c.k };
        flight.current = null;
        dirty.current = true;
        d.x = e.clientX;
        d.y = e.clientY;
        setHover(null);
        return;
      }
    }
    if (e.pointerType !== "mouse") return; // touch has no hover; a tap selects
    const s = pick(sx, sy);
    if (s) {
      if (hover?.s !== s) setHover({ s, x: sx, y: sy });
      return;
    }
    const st = cam.current.k < SUBURB_K ? stateAt(sx, sy) : null;
    if (st) setHover({ state: st, x: sx, y: sy });
    else if (hover) setHover(null);
  };

  const onPointerUp = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    d.pointers.delete(e.pointerId);
    if (d.pointers.size > 0) {
      d.pinch = undefined;
      return;
    }
    drag.current = null;
    if (d.moved) {
      syncFocus();
      return;
    }
    const rect = canvasRef.current!.getBoundingClientRect();
    // A finger cannot single out one of thousands of national-view nodes: on touch, a tap at
    // that zoom opens the state instead, and nodes are tapped once zoomed in.
    const touchNational = e.pointerType !== "mouse" && cam.current.k < SUBURB_K;
    openAt(e.clientX - rect.left, e.clientY - rect.top, touchNational ? 0 : e.pointerType === "mouse" ? 10 : 22);
  };

  // Open the service within `px` of a screen point, or else the state there.
  const openAt = (sx: number, sy: number, px: number) => {
    const s = pick(sx, sy, px);
    if (s) {
      show(s);
      setPanelOpen(false);
      return;
    }
    const st = stateAt(sx, sy);
    if (st && (cam.current.k < SUBURB_K || focus !== st.code)) {
      setFocus(st.code);
      flyTo(fitCamera(stateBoxes[st.code]!));
    } else show(null);
  };

  // Keyboard: arrows move the map, plus and minus zoom, Enter opens what is under the mark.
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return; // the browser's own keys: page zoom, back
    const [ax, ay] = aimPoint();
    const c = cam.current;
    const step = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, [number, number]>)[e.key];
    if (step) {
      cam.current = { ...c, cx: c.cx + (step[0] * 50) / c.k, cy: c.cy + (step[1] * 50) / c.k };
      flight.current = null;
      dirty.current = true;
    } else if (e.key === "+" || e.key === "=") zoomAt(ax, ay, 1.5);
    else if (e.key === "-") zoomAt(ax, ay, 1 / 1.5);
    else if (e.key === "Enter") openAt(ax, ay, c.k < SUBURB_K ? 0 : AIM); // as for touch: a state first, then a service
    else return;
    e.preventDefault();
    aim.current = true;
    if (e.key !== "Enter") syncFocus();
  };

  const goHome = () => {
    if (!bounds) return;
    setFocus(null);
    show(null);
    flyTo(fitCamera(bounds));
    canvasRef.current?.focus(); // the button that was pressed goes with the state
  };

  const moveTo = (s: Service) => {
    setFocus(s.st || null);
    setPanelOpen(false);
    if (s.i < 0) {
      flyTo(fitCamera(stateBoxes[s.st] ?? bounds!));
      return;
    }
    const { w, h } = size.current;
    const k = 1.4;
    const [target, targetY] = clearPoint(true);
    flyTo({ cx: s.x - (target - w / 2) / k, cy: s.y - (targetY - h / 2) / k, k });
  };

  const goTo = (s: Service) => {
    show(s);
    moveTo(s);
    setQuery("");
  };

  // ---- A service's own address: /?service=SE-00000000. Back and Forward open what was open.
  const show = (s: Service | null) => {
    if (s !== selected) window.history.pushState(null, "", s ? `?service=${s.se}` : window.location.pathname);
    setSelected(s);
  };
  const openAddress = useRef(() => {});
  openAddress.current = () => {
    const se = new URLSearchParams(window.location.search).get("service")?.toUpperCase();
    const s = [...(data?.services ?? []), ...(data?.offMap ?? [])].find((x) => x.se === se);
    if (s) moveTo(s);
    else if (se) window.history.replaceState(null, "", window.location.pathname);
    setSelected(s ?? null);
    setQuery(!s && se && /^SE-\d{8}$/.test(se) ? se : "");
  };
  useEffect(() => {
    if (!data) return;
    const open = () => openAddress.current();
    if (window.location.search) open();
    window.addEventListener("popstate", open);
    return () => window.removeEventListener("popstate", open);
  }, [data]);

  // ---- Search
  const index = useMemo(() => [...(data?.services ?? []), ...(data?.offMap ?? [])].map(searchable), [data]);
  const searched = query.trim().length >= 2;
  const found = useMemo(() => {
    const q = plain(query);
    if (q.length < 2) return [];
    const words = wordsOf(query);
    return index
      .map((entry) => ({ s: entry.s, rank: matchRank(entry, q, words) }))
      .filter((m) => m.rank >= 0)
      .sort((a, b) => a.rank - b.rank || byName.compare(a.s.n ?? "\uffff", b.s.n ?? "\uffff"))
      .map((m) => m.s);
  }, [index, query]);
  const results = useMemo(() => found.filter((s) => visible(s, filter)), [found, filter]);
  const hidden = found.length - results.length;
  const hiddenNote =
    hidden > 0
      ? `${hidden.toLocaleString()} ${results.length > 0 ? "more " : ""}${hidden === 1 ? "match is" : "matches are"} hidden by the filters.`
      : "";
  // "Show more" moves down or goes, so the keyboard goes to the first result it brought.
  useEffect(() => {
    if (shown > RESULTS_SHOWN) resultsRef.current?.children[shown - MORE_SHOWN]?.querySelector("button")?.focus();
  }, [shown]);

  // ---- Numbers for the panel (always with a denominator and the window).
  const totals = useMemo(() => {
    if (!data) return null;
    const scope = focus ? data.services.filter((s) => s.st === focus) : data.services;
    return {
      services: scope.length,
      byNumber: scope.filter((s) => s.ak > 0).length,
      nameOnly: scope.filter((s) => s.a > 0 && s.ak === 0).length,
      ever: scope.filter((s) => data.actions[s.se]?.some((a) => a[3])).length,
      rated: scope.filter((s) => s.r > 0).length,
      ratings: [5, 4, 3, 2, 1, 0].map((r) => scope.filter((s) => s.r === r).length),
    };
  }, [data, focus]);

  if (error) return <div className="grid h-dvh place-items-center bg-night text-chalk">Could not load data: {error}</div>;

  const win = data?.meta.window;
  const winText = win ? `${fmtDate(win.start)} to ${fmtDate(win.end)}` : "";
  const focusState = data?.states.find((s) => s.code === focus);

  return (
    <div className="relative h-dvh w-full overflow-hidden bg-night text-chalk">
      <canvas
        ref={canvasRef}
        className="absolute inset-0 h-full w-full touch-none -outline-offset-2"
        style={{ cursor: hover?.s ? "pointer" : hover?.state ? "zoom-in" : "grab" }}
        tabIndex={0}
        role="application"
        aria-label="Map of Australia. Each point is an approved children's education and care service, placed in its suburb. Arrow keys move the map, plus and minus zoom, and Enter opens the service or state under the centre mark. The search box finds a service by name."
        onKeyDown={onKeyDown}
        onFocus={(e) => (aim.current = e.currentTarget.matches(":focus-visible"))}
        onBlur={() => (aim.current = false)}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={() => setHover(null)}
      />

      {/* Left panel */}
      <aside
        className={`pointer-events-none absolute inset-0 ${searched ? "z-30" : "z-10"} flex flex-col gap-3 overflow-y-auto p-3 md:right-auto md:w-full md:max-w-[380px] md:gap-5 md:bg-night/90 md:p-7 md:backdrop-blur md:pointer-events-auto ${
          panelOpen ? "max-md:bg-night/90 max-md:backdrop-blur max-md:pointer-events-auto" : ""
        }`}
      >
        <header ref={headerRef} className="pointer-events-auto enter max-md:rounded-md max-md:bg-night/85 max-md:px-3 max-md:py-2.5 max-md:backdrop-blur">
          <p className="font-mono text-[10px] tracking-[0.14em] text-ember uppercase md:text-[11px] md:tracking-[0.18em]">
            Independent · non-commercial · public records
          </p>
          <h1 className="mt-1 font-display text-[20px] leading-[1.05] font-semibold tracking-tight md:mt-2 md:text-[28px]">Transparency in Care</h1>
          <p className="mt-1.5 text-[13px] leading-snug text-chalk/85 md:mt-2 md:text-[14px] md:text-mist">
            Approved childcare services across Australia on one map, with the enforcement actions this site has found in regulators&apos; published registers.
          </p>
          <button onClick={() => setAbout(true)} className="mt-1 hidden py-1 font-mono text-[11px] text-ember hover:underline md:inline">
            About this site →
          </button>
          {/* Phones: the full key is folded away, so the header says what each mark means. Shown once
              the data has loaded, so the window is never approximated. */}
          {data && (
            <div className="mt-2 space-y-0.5 text-[11.5px] leading-snug text-mist md:hidden">
              {mode === "enforcement" ? (
                <>
                  <p>
                    <span className="mr-1.5 inline-block h-2 w-2 rounded-full align-middle" style={{ background: `rgb(${EMBER})` }} aria-hidden="true" />
                    Solid orange: an enforcement action issued {winText}, matched by approval number.
                  </p>
                  <p>
                    <span className="mr-1.5 inline-block h-2 w-2 rounded-full border align-middle" style={{ borderColor: `rgb(${EMBER})` }} aria-hidden="true" />
                    Orange ring: matched by name only, not confirmed.
                  </p>
                  <p>
                    <span className="mr-1.5 inline-block h-1.5 w-1.5 align-middle" style={{ background: `rgba(${CHALK},0.45)` }} aria-hidden="true" />
                    Grey: none issued in that time was matched to the service in the registers this site collects, which is not evidence that a service is safe.
                  </p>
                </>
              ) : (
                <p>
                  Colours show each service&apos;s National Quality Standard rating, issued by its regulator and published in the National Registers, captured{" "}
                  {fmtDate(data.meta.captured.ratings)}. The scale is under Key and numbers.
                </p>
              )}
            </div>
          )}
        </header>

        <div className="pointer-events-auto relative z-30 enter" style={{ ["--delay" as string]: "0.15s" }}>
          <label htmlFor="search" className="sr-only">
            Search services, suburbs, postcodes, providers or approval numbers
          </label>
          <input
            ref={searchRef}
            id="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setShown(RESULTS_SHOWN);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && results[0]) goTo(results[0]);
              if (e.key === "Escape") setQuery("");
            }}
            placeholder="Service, suburb, postcode or provider"
            className="w-full rounded-md border border-mist/70 bg-night/80 px-3 py-2.5 font-mono text-[12px] text-chalk backdrop-blur placeholder:text-mist focus:border-ember"
            autoComplete="off"
          />
          <p role="status" className="sr-only">
            {!searched
              ? ""
              : results.length === 0
                ? hidden > 0
                  ? "No service shown."
                  : "No service found."
                : results.length > shown
                  ? `${shown} of ${results.length.toLocaleString()} matches shown.`
                  : `${results.length} ${results.length === 1 ? "match" : "matches"} shown.`}{" "}
            {hiddenNote}
          </p>
          {searched && data && (
            <div className="absolute z-20 mt-1 max-h-[56dvh] w-full overflow-y-auto rounded-md border border-edge bg-night">
              {results.length > 0 ? (
                <ul ref={resultsRef} aria-label="Search results">
                  {results.slice(0, shown).map((s) => (
                    <li key={s.se}>
                      <button className="block w-full px-3 py-2 text-left -outline-offset-2 hover:bg-edge focus:bg-edge" onClick={() => goTo(s)}>
                        <span className="block truncate text-[13px]">{s.n ?? "Name withheld"}</span>
                        <span className="block font-mono text-[10px] text-mist">
                          {[s.se, [s.sub, s.st, s.pc].filter(Boolean).join(" "), s.i < 0 && "not on the map"].filter(Boolean).join(" · ")}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="px-3 py-2 text-[13px]">{hidden > 0 ? "No service shown." : "No service found."}</p>
              )}
              {results.length > shown && (
                <button
                  className="block w-full border-t border-edge px-3 py-2 text-left font-mono text-[11px] text-ember -outline-offset-2 hover:underline"
                  onClick={() => setShown(shown + MORE_SHOWN)}
                >
                  Show more ({shown} of {results.length.toLocaleString()} shown)
                </button>
              )}
              {hidden > 0 && (
                <p className="border-t border-edge px-3 py-2 text-[11px] text-mist">
                  {hiddenNote}{" "}
                  <button
                    className="text-ember underline underline-offset-2 hover:no-underline"
                    onClick={() => {
                      setFilter(NO_FILTER);
                      searchRef.current?.focus(); // the button goes with the filters
                    }}
                  >
                    Clear the filters
                  </button>
                </p>
              )}
            </div>
          )}
        </div>

        {/* Phone toolbar: the map stays clear until the reader asks for the panel */}
        <div ref={toolbarRef} className="pointer-events-auto flex flex-wrap gap-2 font-mono text-[11px] md:hidden">
          <button onClick={() => setAbout(true)} className="rounded-md border border-ember/60 bg-night/85 px-3 py-2 text-chalk backdrop-blur">
            About this site
          </button>
          <button
            onClick={() => {
              if (!panelOpen) show(null);
              setPanelOpen(!panelOpen);
            }}
            aria-expanded={panelOpen}
            className="rounded-md border border-edge bg-night/85 px-3 py-2 text-chalk backdrop-blur"
          >
            {panelOpen ? "Show map ✕" : "Key and numbers ▾"}
          </button>
          {focus && (
            <button onClick={goHome} className="rounded-md border border-edge bg-night/85 px-3 py-2 text-mist backdrop-blur">
              ← Australia
            </button>
          )}
        </div>

        <div className={`flex flex-col gap-3 md:gap-5 ${panelOpen ? "max-md:min-h-[50dvh] max-md:flex-1 max-md:overflow-y-auto" : "max-md:hidden"}`}>
        <section className="pointer-events-auto enter rounded-md border border-edge bg-night/70 p-4 backdrop-blur" style={{ ["--delay" as string]: "0.3s" }}>
          <div className="flex items-center justify-between">
            <h2 className="font-mono text-[11px] tracking-[0.14em] text-mist uppercase">Indicator</h2>
            <div className="flex rounded border border-edge p-0.5 font-mono text-[11px]" role="group" aria-label="Indicator">
              {(["enforcement", "rating"] as Mode[]).map((m) => (
                <button
                  key={m}
                  aria-pressed={mode === m}
                  onClick={() => setMode(m)}
                  className={`rounded-sm px-2.5 py-1 capitalize ${mode === m ? "bg-chalk text-night" : "text-mist hover:text-chalk"}`}
                >
                  {m === "enforcement" ? "Enforcement" : "NQS rating"}
                </button>
              ))}
            </div>
          </div>

          {mode === "enforcement" ? (
            <ul className="mt-3 space-y-1.5 text-[12px] text-chalk/90">
              <li className="flex items-center gap-2">
                <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: `rgb(${EMBER})` }} /> Published enforcement action, matched by approval number
              </li>
              <li className="flex items-center gap-2">
                <span className="inline-block h-2.5 w-2.5 rounded-full border" style={{ borderColor: `rgb(${EMBER})` }} /> Matched by name only, not confirmed
              </li>
              <li className="flex items-center gap-2">
                <span className="inline-block h-2 w-2" style={{ background: `rgba(${CHALK},0.4)` }} /> No action matched in the window
              </li>
              <li className="flex items-center gap-2 text-mist">
                <span className="inline-block h-2.5 w-2.5 rounded-full border border-ember/60" /> Pulsing: latest action in the final 12 months of the window
              </li>
            </ul>
          ) : (
            <ul className="mt-3 space-y-1.5 text-[12px] text-chalk/90">
              {[5, 4, 3, 2, 1, 0].map((r, i) => (
                <li key={r} className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2">
                    <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: RATING_COLOUR[r] }} />
                    {RATING_LABEL[r]}
                  </span>
                  <span className="font-mono text-mist">{totals?.ratings[i]?.toLocaleString()}</span>
                </li>
              ))}
            </ul>
          )}

          <div className="mt-4 flex flex-wrap gap-x-4 border-t border-edge pt-2 text-[12px] text-mist">
            {(
              [
                ["centre", "Centre-based care"],
                ["fdc", "Family day care"],
                ["flaggedOnly", "Only services with actions"],
              ] as [keyof Filter, string][]
            ).map(([key, label]) => (
              <label key={key} className="flex cursor-pointer items-center gap-1.5 py-1">
                <input
                  type="checkbox"
                  checked={filter[key]}
                  onChange={(e) => setFilter({ ...filter, [key]: e.target.checked })}
                  className="accent-[#e8833a]"
                />
                {label}
              </label>
            ))}
          </div>
        </section>

        {totals && (
          <section className="pointer-events-auto enter rounded-md border border-edge bg-night/70 p-4 backdrop-blur" style={{ ["--delay" as string]: "0.45s" }}>
            <h2 ref={numbersRef} tabIndex={-1} className="font-mono text-[11px] tracking-[0.14em] text-mist uppercase">
              {focusState ? focusState.name : "Australia"}
            </h2>
            <p className="mt-2 font-display text-[30px] leading-none font-semibold tabular-nums">
              {totals.byNumber.toLocaleString()}
              <span className="text-[16px] font-normal text-mist"> of {totals.services.toLocaleString()} services on the map</span>
            </p>
            <p className="mt-1.5 text-[12px] leading-snug text-mist">
              have at least one published enforcement action issued {winText}, matched by approval number. Counting actions of any date, it is{" "}
              {totals.ever.toLocaleString()}.
            </p>
            {totals.nameOnly > 0 && (
              <p className="mt-1.5 text-[12px] leading-snug text-mist">
                <span className="mr-1.5 inline-block h-2 w-2 rounded-full border align-middle" style={{ borderColor: `rgb(${EMBER})` }} aria-hidden="true" />
                Possible matches by name only, not confirmed and not included above: {totals.nameOnly.toLocaleString()}.
                {(!focus || focus === "QLD") && " Queensland's register prints no approval numbers, so every match from it is by name."}
              </p>
            )}
            {!focus && data && (
              <table className="mt-3 w-full text-[11px]">
                <caption className="sr-only">
                  Services with a published enforcement action issued {winText} and matched by approval number, by state, with the dates each register&apos;s records
                  cover and when it was last read
                </caption>
                <thead>
                  <tr className="text-left font-mono text-mist">
                    <th className="font-normal">State</th>
                    <th className="pl-2 text-right font-normal">Services</th>
                    <th className="pl-2 text-right font-normal">Matched</th>
                    <th className="pl-2.5 font-normal">Records cover</th>
                  </tr>
                </thead>
                <tbody className="tabular-nums">
                  {data.states.map((st) => (
                    <tr
                      key={st.code}
                      className="cursor-pointer hover:text-ember"
                      // The table goes once a state is chosen: the keyboard moves to the heading that now names the state.
                      onClick={() => (setFocus(st.code), flyTo(fitCamera(stateBoxes[st.code]!)), numbersRef.current?.focus())}
                    >
                      <td>
                        <button className="min-w-6 py-1 pr-2 text-left" aria-label={`${st.code}: show ${st.name} on the map`}>
                          {st.code}
                        </button>
                      </td>
                      <td className="text-right">{st.services.toLocaleString()}</td>
                      <td className="text-right">{st.byNumber.toLocaleString()}</td>
                      <td className="py-0.5 pl-2.5 whitespace-nowrap">
                        {data.meta.records[st.code] ? (
                          <>
                            {data.meta.records[st.code]!.map(fmtMonth).join(" to ")}
                            <span className="block text-mist">last read {fmtDate(data.meta.captured.read[st.code] ?? null)}</span>
                          </>
                        ) : (
                          <span className="text-mist">not collected yet</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="mt-3 text-[11px] leading-snug text-mist/80">
              States cannot be compared from these numbers: each register covers different years and publishes different things. Absence of a published action is not
              evidence of safety.
            </p>
            {!focus && (
              <p className="mt-2 text-[11px] leading-snug text-mist/80">
                Enforcement actions for the Northern Territory are not collected yet. Services there show their ratings and
                any Australian Government action only.
              </p>
            )}
            {data && (
              <p className="mt-2 font-mono text-[10px] text-mist/80">
                Ratings captured {fmtDate(data.meta.captured.ratings)}.{" "}
                {focus && data.meta.captured.registers[focus]
                  ? `${recordsReach(data.meta, focus)}${
                      registerStale(data.meta, focus) ? " The register could not be read again since: an action it has removed may still be shown." : ""
                    }`
                  : "Register dates under About this site."}
              </p>
            )}
            {focus && data?.meta.coverage[focus] && <p className="mt-2 text-[11px] leading-snug text-mist/80">{data.meta.coverage[focus]}</p>}
          </section>
        )}

        <div className="pointer-events-auto mt-auto flex flex-wrap gap-x-3 pb-2 font-mono text-[11px] text-mist">
          {focus && (
            <button onClick={goHome} className="hidden py-1 hover:text-chalk md:inline">
              ← Australia
            </button>
          )}
          <button onClick={() => setAbout(true)} className="hidden py-1 hover:text-chalk md:inline">
            About this site
          </button>
          <a href="/method" className="py-1 hover:text-chalk">
            Method
          </a>
          <a href="/corrections" className="py-1 hover:text-chalk">
            Corrections
          </a>
          <a href="/about" className="py-1 hover:text-chalk">
            About
          </a>
          <a href="/privacy" className="py-1 hover:text-chalk">
            Privacy
          </a>
        </div>
        </div>
      </aside>

      {/* Hover card */}
      {hover && !drag.current && (hover.s || hover.state) && (
        <div
          className="pointer-events-none absolute z-30 w-[260px] rounded-md border border-edge bg-night/95 p-3 text-[12px] shadow-xl backdrop-blur"
          style={{
            left: Math.min(hover.x + 16, size.current.w - 276),
            top: Math.min(hover.y + 16, size.current.h - 170),
          }}
        >
          {hover.s ? <HoverService s={hover.s} winText={winText} /> : hover.state ? <HoverState st={hover.state} winText={winText} /> : null}
        </div>
      )}

      {/* Detail panel */}
      {selected && data && (
        <Detail
          s={selected}
          data={data}
          winText={winText}
          siblings={(selected.pr && byProvider.get(selected.pr)?.length) || (selected.i < 0 ? 0 : 1)}
          onClose={() => {
            show(null);
            canvasRef.current?.focus();
          }}
        />
      )}

      {about && data && <About data={data} winText={winText} onClose={() => setAbout(false)} />}

      {!data && (
        <div className="absolute inset-0 grid place-items-center font-mono text-[12px] tracking-[0.2em] text-mist uppercase">Loading the register</div>
      )}
    </div>
  );
}

function HoverService({ s, winText }: { s: Service; winText: string }) {
  return (
    <>
      <p className="leading-snug font-medium">{s.n ?? <span className="text-mist italic">Name withheld: may name an individual</span>}</p>
      <p className="mt-0.5 font-mono text-[10px] text-mist">
        {s.se} · {s.sub} {s.st}
      </p>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-mist">Rating</dt>
        <dd className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full" style={{ background: RATING_COLOUR[s.r] }} />
          {RATING_LABEL[s.r]}
          {s.ri ? <span className="text-mist">({s.ri})</span> : null}
        </dd>
        <dt className="text-mist">Actions</dt>
        <dd>
          {s.a > 0 ? (
            <span className="text-ember">
              {s.a} in the window{s.ak < s.a ? `, ${s.a - s.ak} by name only` : ""}
            </span>
          ) : s.at > 0 ? (
            "None matched in the window"
          ) : (
            "None matched"
          )}
          {s.at > s.a ? <span className="text-mist"> ({s.at - s.a} other on file)</span> : null}
        </dd>
      </dl>
      <p className="mt-2 text-[10px] leading-snug text-mist">{winText}. Click for detail and the provider&apos;s other services.</p>
    </>
  );
}

function HoverState({ st, winText }: { st: State; winText: string }) {
  return (
    <>
      <p className="font-medium">{st.name}</p>
      <p className="mt-1 text-mist">
        <span className="text-chalk tabular-nums">{st.byNumber.toLocaleString()}</span> of {st.services.toLocaleString()} services matched by approval number to a
        published enforcement action, {winText}.{st.nameOnly > 0 && ` Possible matches by name only: ${st.nameOnly.toLocaleString()}.`}
      </p>
      <p className="mt-2 font-mono text-[10px] text-mist">Click to zoom in</p>
    </>
  );
}

function inWindow(date: string | null, w: { start: string; end: string } | null) {
  return Boolean(date && w && date >= w.start && date <= w.end);
}

/** Notices that tell a provider to put something right, so a reader will ask whether it was. */
const ASKS_FOR_A_FIX = ["compliance_notice", "compliance_direction", "emergency_action_notice"];
const LAWS_SHOWN = 5;

function LawList({ laws }: { laws: [string, string[]][] }) {
  return (
    <ul className="mt-1 space-y-1">
      {laws.map(([label, refs]) => (
        <li key={label + refs[0]} className="text-[12px] leading-snug">
          {label && <span className="text-chalk">{label} </span>}
          <span className="font-mono text-[10px] text-mist">{refs.join(", ")}</span>
        </li>
      ))}
    </ul>
  );
}

/** Why the regulator acted and whether the register says it was put right, in the register's words or its list of laws. */
function Why({ a }: { a: Action }) {
  const r = a[6] ?? {};
  const laws = r.l ?? [];
  const heading = "font-mono text-[10px] tracking-[0.1em] text-mist uppercase";
  return (
    <div className="mt-2 border-t border-edge pt-2">
      <h4 className={heading}>{a[2] === "CTH" ? "What the register says" : "Why the regulator acted"}</h4>
      {r.t && <p className="mt-1 text-[12px] leading-snug text-chalk">&ldquo;{r.t}&rdquo;</p>}
      {laws.length > 0 && (
        <>
          <p className="mt-1.5 text-[11px] text-mist">
            {r.q ? "Laws cited" : "Laws the register says were not followed"} ({laws.reduce((n, [, refs]) => n + refs.length, 0)})
          </p>
          <LawList laws={laws.slice(0, LAWS_SHOWN)} />
          {laws.length > LAWS_SHOWN && (
            <details>
              <summary className="cursor-pointer py-1 text-[11px] text-ember hover:underline">Show {laws.length - LAWS_SHOWN} more</summary>
              <LawList laws={laws.slice(LAWS_SHOWN)} />
            </details>
          )}
          {!r.t && !r.w && a[2] !== "SA" && <p className="mt-1.5 text-[11px] text-mist">The register lists the laws, not what happened.</p>}
        </>
      )}
      {r.b && <p className="mt-1 text-[11px] text-mist">The register counts {r.b}. Its page does not name them; the primary record may.</p>}
      {r.q && !laws.length && <p className="mt-1 text-[11px] text-mist">The register says more in its own words.</p>}
      {a[2] === "SA" && !r.w && (
        <p className="mt-1.5 text-[11px] text-mist">
          South Australia&apos;s copyright terms do not let this site repeat the register&apos;s own text. Read the rest in the primary record.
        </p>
      )}
      {r.w && (
        <p className="mt-1 text-[11px] text-mist">This site leaves out the register&apos;s text because it may identify a person. See the primary record.</p>
      )}
      {!r.t && !laws.length && !r.q && !r.b && !r.w && (
        <p className="mt-1 text-[11px] text-mist">
          {a[2] === "WA" ? "Western Australia's register does not print reasons." : "The register entry gives no reason. The primary record may say more."}
        </p>
      )}
      {(r.o || (ASKS_FOR_A_FIX.includes(a[1]) && !r.w)) && (
        <>
          <h4 className={`mt-2 ${heading}`}>Has it been fixed?</h4>
          <p className="mt-1 text-[12px] leading-snug text-chalk">{r.o ?? "This register entry does not say."}</p>
        </>
      )}
    </div>
  );
}

function Detail({ s, data, winText, siblings, onClose }: { s: Service; data: AtlasData; winText: string; siblings: number; onClose: () => void }) {
  const acts = data.actions[s.se] ?? [];
  const provider = s.pr ? data.providers[s.pr] : undefined;
  const group = s.g ? data.groups[s.g] : undefined;
  // Opening a record moves the keyboard and the screen reader to it.
  const panel = useRef<HTMLElement>(null);
  useEffect(() => panel.current?.focus(), [s]);
  const [copied, setCopied] = useState<{ se: string; label: string } | null>(null);
  const copyLink = () =>
    navigator.clipboard.writeText(window.location.href).then(
      () => setCopied({ se: s.se, label: "Link copied" }),
      () => setCopied({ se: s.se, label: "Not copied: use the address bar" }),
    );
  const offMap = s.pr ? data.offMap.filter((x) => x.pr === s.pr).length : s.i < 0 ? 1 : 0;
  const held = siblings + offMap;
  const lines = s.i >= 0 && siblings > 1 ? ", linked by the lines" : "";
  return (
    <aside
      ref={panel}
      tabIndex={-1}
      onKeyDown={(e) => e.key === "Escape" && onClose()}
      className="absolute inset-x-0 bottom-0 z-20 max-h-[62dvh] overflow-y-auto rounded-t-xl border-t border-edge bg-night/95 p-5 -outline-offset-2 backdrop-blur md:inset-x-auto md:inset-y-0 md:right-0 md:max-h-none md:w-full md:max-w-[400px] md:rounded-none md:border-t-0 md:border-l md:p-6"
      aria-label="Service detail"
    >
      <div className="mx-auto -mt-2 mb-3 h-1 w-10 rounded-full bg-edge md:hidden" aria-hidden="true" />
      <button onClick={onClose} className="float-right -mt-1.5 -mr-2 px-2 py-1.5 font-mono text-[11px] text-mist hover:text-chalk" aria-label="Close detail">
        Close ✕
      </button>
      <button
        onClick={() => void copyLink()}
        className="float-right -mt-1.5 px-2 py-1.5 font-mono text-[11px] text-ember hover:underline"
      >
        {copied?.se === s.se ? copied.label : "Copy link"}
      </button>
      <p className="font-mono text-[11px] tracking-[0.14em] text-mist uppercase">{s.t ?? "Approved service"}</p>
      <h2 className="mt-2 font-display text-[22px] leading-tight font-semibold">
        {s.n ?? <span className="text-mist italic">Name withheld: may name an individual</span>}
      </h2>
      <p className="mt-1 font-mono text-[11px] text-mist">
        {s.se}
        {s.sub && ` · ${s.sub}, ${s.st} ${s.pc ?? ""}`}
      </p>
      {s.i < 0 && (
        <p className="mt-2 text-[12px] text-mist">
          Not on the map: {s.sub ? "this site could not place its suburb." : "the National Registers give no address for it."}
        </p>
      )}
      {!s.live && <p className="mt-2 text-[12px] text-ember">This approval is not in the current National Registers export.</p>}

      <section className="mt-6">
        <h3 className="font-mono text-[11px] tracking-[0.14em] text-mist uppercase">NQS rating</h3>
        <p className="mt-2 flex items-center gap-2 text-[15px]">
          <span className="inline-block h-3 w-3 rounded-full" style={{ background: RATING_COLOUR[s.r] }} />
          {RATING_LABEL[s.r]}
          {s.ri && <span className="text-[12px] text-mist">overall, issued {s.ri}</span>}
        </p>
        {s.q && (
          <ol aria-label="Ratings of the seven quality areas" className="mt-2 space-y-1 border-l border-edge pl-3 text-[12px] leading-snug">
            {[...s.q].map((code, i) => (
              <li key={i} className="flex items-baseline justify-between gap-3">
                <span className="text-mist">
                  {i + 1} {QUALITY_AREAS[i]}
                </span>
                <span className="shrink-0 text-right max-w-[45%]">{RATING_LABEL[Number(code)]}</span>
              </li>
            ))}
          </ol>
        )}
        {s.ri && (Number(s.ri.slice(-4)) < 2018 || s.ri === "Jan 2018") && (
          <p className="mt-2 text-[11px] leading-snug text-mist">
            Issued before the standard changed on 1 February 2018. Area 7 was then called Leadership and service management.
          </p>
        )}
        <p className="mt-2 text-[11px] leading-snug text-mist">
          {s.r > 0 && `${s.r === 5 ? "The Excellent rating is awarded by ACECQA, the area ratings" : "Rated"} by the ${s.st || "state or territory"} regulatory authority. `}Source: Australian Children&apos;s Education and Care Quality Authority (ACECQA), National Registers,
          captured {fmtDate(data.meta.captured.ratings)}.
        </p>
      </section>

      <section className="mt-6">
        <h3 className="font-mono text-[11px] tracking-[0.14em] text-mist uppercase">Published enforcement actions</h3>
        <p className="mt-2 text-[15px]">
          {s.a > 0 ? (
            <>
              <span className="text-ember">{s.a}</span> in {winText}
            </>
          ) : s.at > 0 ? (
            <>We found no enforcement action issued {winText} that is matched to this service in the records we hold.</>
          ) : (
            <>We found no enforcement action matched to this service in the records we hold.</>
          )}
        </p>
        <p className="mt-1 text-[12px] leading-snug text-mist">{recordsReach(data.meta, s.st)}</p>
        {s.ak < s.a && (
          <p className="mt-1 text-[11px] text-mist">{s.a - s.ak} matched to this service by name only, not confirmed by approval number.</p>
        )}
        {s.at > s.a && (
          <p className="mt-1 text-[11px] text-mist">
            {s.at - s.a} further published action{s.at - s.a === 1 ? "" : "s"} on file {s.an ? "issued outside the window or with no published date" : "issued outside the window"}, listed below for completeness.
          </p>
        )}
        <ul className="mt-3 space-y-2">
          {acts.map((a, i) => (
            <li
              key={i}
              className={`rounded border border-edge p-2.5 text-[12px] ${inWindow(a[0], data.meta.window) ? "" : "opacity-80"}`}
            >
              <p className="flex justify-between gap-2">
                <span>{ACTION_LABEL[a[1]] ?? a[1]}</span>
                <span className="shrink-0 font-mono text-[10px] text-mist">
                  {fmtDate(a[0])}
                  {inWindow(a[0], data.meta.window) ? "" : a[0] ? " · outside window" : " · not counted"}
                </span>
              </p>
              <p className="mt-1 text-[11px] text-mist">
                {JURISDICTION_LABEL[a[2]] ?? a[2]} · {a[3] ? "matched by approval number" : "matched by name only"} · captured{" "}
                {fmtDate(data.meta.captured.registers[a[2]] ?? null)}
              </p>
              {a[1] === "approval_suspended" && <p className="mt-1 text-[11px] text-chalk">{suspensionPeriod(a[5])}</p>}
              <Why a={a} />
              {s.tr && a[0] && a[0] < s.tr && (
                <p className="mt-1 text-[11px] text-chalk">
                  Dated before this service&apos;s approval was last transferred, on {fmtDate(s.tr)}, so it may have been issued to an earlier provider, not the one shown below.
                </p>
              )}
              {registerStale(data.meta, a[2]) && (
                <p className="mt-1 text-[11px] text-ember">
                  This register has not been refreshed since {fmtDate(data.meta.captured.read[a[2]] ?? null)}. The regulator may have changed or removed this record: check the primary record.
                </p>
              )}
              {a[4] && (
                <a href={a[4]} target="_blank" rel="noreferrer" className="inline-block py-1 text-[11px] text-ember underline-offset-2 hover:underline">
                  Primary record{a[4].includes("#page=") ? `, page ${a[4].split("#page=")[1]}` : ""} ↗
                </a>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-3 text-[11px] leading-snug text-mist/80">
          A compliance notice, a prosecution and a conviction are different things. Absence of a published action is not evidence of safety.{" "}
          {data.meta.coverage[s.st] ?? ""}
        </p>
      </section>

      <section className="mt-6">
        <h3 className="font-mono text-[11px] tracking-[0.14em] text-mist uppercase">Approved provider</h3>
        <p className="mt-2 text-[14px]">{provider?.n ?? s.pn ?? <span className="text-mist italic">Name withheld: may name an individual</span>}</p>
        <p className="mt-0.5 font-mono text-[11px] text-mist">{s.pr ?? "Provider approval number not published"}</p>
        <p className="mt-2 text-[12px] text-mist">
          Holds {held.toLocaleString()} service{held === 1 ? "" : "s"}
          {offMap === 0
            ? ` on this map${lines}`
            : siblings === 0
              ? `, ${held === 1 ? "not" : "none of them"} on this map`
              : `: ${siblings.toLocaleString()} on this map${lines}, and ${offMap.toLocaleString()} not on it`}
          .
          {provider?.pa?.length ? ` ${provider.pa.length} published action${provider.pa.length === 1 ? "" : "s"} name this provider but cannot be listed against a service here: the register names no service, or one this site could not match to the current National Registers.` : ""}
        </p>
        {group && (
          <p className="mt-2 text-[12px] text-mist">
            Part of the {group.name ?? "corporate"} group (ABN {group.abn}) in the{" "}
            <a href={group.statement} target="_blank" rel="noreferrer" className="text-ember underline underline-offset-2 hover:no-underline">
              Modern Slavery Statements Register ↗
            </a>
            , {group.period}.
          </p>
        )}
      </section>

      <section className="mt-6 border-t border-edge pt-3 text-[12px]">
        {s.sb ? (
          <>
            <a href={`${STARTINGBLOCKS}/${s.sb}`} target="_blank" rel="noreferrer" className="block py-1 text-ember hover:underline">
              This service on StartingBlocks.gov.au ↗
            </a>
            <p className="text-[11px] text-mist">The authoritative record. Linked by service name; check the approval number {s.se} on that page.</p>
          </>
        ) : (
          <>
            <a href={STARTINGBLOCKS} target="_blank" rel="noreferrer" className="block py-1 text-ember hover:underline">
              Find this service on StartingBlocks.gov.au ↗
            </a>
            <p className="text-[11px] text-mist">The authoritative record. Search for {s.n ? `"${s.n}"` : "the service"}{s.sub && ` in ${s.sub} ${s.pc ?? ""}`}.</p>
          </>
        )}
        <a
          href={CORRECTIONS_EMAIL ? `mailto:${CORRECTIONS_EMAIL}?subject=${encodeURIComponent(`Correction or reply: ${s.se}`)}` : "#corrections"}
          className="mt-2 block py-1 text-mist hover:text-chalk"
        >
          Corrections and right of reply{CORRECTIONS_EMAIL ? ` (${CORRECTIONS_EMAIL})` : ""}
        </a>
        <a href="/corrections" className="block py-1 text-mist hover:text-chalk">
          How corrections work
        </a>
      </section>
    </aside>
  );
}

function About({ data, winText, onClose }: { data: AtlasData; winText: string; onClose: () => void }) {
  const m = data.meta;
  const former = m.services_placed - m.services_placed_in_register;
  // A modal dialog: the browser keeps the keyboard inside it, closes it on Escape and hands focus back.
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-label="About this site"
      className="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-[640px] overflow-y-auto rounded-md border border-edge bg-night p-5 text-[13px] leading-relaxed text-chalk/90 backdrop:bg-night/80 backdrop:backdrop-blur md:p-7"
    >
      <button onClick={() => dialog.current?.close()} className="float-right -mt-1.5 -mr-2 px-2 py-1.5 font-mono text-[11px] text-mist hover:text-chalk">
        Close ✕
      </button>
      <h2 className="font-display text-[22px] font-semibold">About this site</h2>
      <p className="mt-3">
        Transparency in Care is an independent, non-commercial, public-interest website. It is not run by a government agency or a regulator, and it sells
        nothing.
      </p>

      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">What it shows</h3>
      <p className="mt-2">
        Children&apos;s education and care services approved under the National Quality Framework, such as long day care and family day care, as listed on
        the National Registers. {m.services_placed_in_register.toLocaleString()} of {m.services_in_register.toLocaleString()} are on the map (see Sources and
        method). For each service it shows the enforcement actions found in the registers listed under When each source was captured, its National Quality
        Standard rating, and a link to its StartingBlocks.gov.au page where one matches its name, otherwise to the StartingBlocks search.
      </p>

      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">Why it exists</h3>
      <p className="mt-2">
        Regulators publish selected enforcement actions on their own websites, each in its own format. This site brings together the records from the registers
        it collects, with links to the regulators&apos; own records, so a parent, a journalist or a researcher can check a service quickly.
      </p>

      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">How to read the map</h3>
      <ul className="mt-2 list-disc space-y-1 pl-5">
        <li>Solid orange: at least one enforcement action issued {winText}, matched to the service by its approval number.</li>
        <li>Orange ring: matched by name only, so not confirmed.</li>
        <li>
          Grey: no action issued in that time was matched to the service in the registers this site collects. Some registers and years are not collected: see the note for each state.
        </li>
        <li>Tap or click a service to see it, each action with a link to the regulator&apos;s record, and its rating. Search finds a service, suburb, postcode, provider or approval number.</li>
      </ul>

      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">What it does not tell you</h3>
      <p className="mt-2">
        A grey mark is not evidence that a service is safe. Regulators publish different things, for different lengths of time, so differences between states
        can reflect what is published rather than how services perform, and counts are not comparable between states. Each action is shown under a common type
        name, with a link to the regulator&apos;s record for its exact wording. A compliance notice, a prosecution and a conviction are different things.
      </p>

      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">Sources and method</h3>
      <p className="mt-2">
        Each point is a service, placed at the centre of its suburb. Street addresses are never shown: family day care can
        operate from a home. {(m.services_in_register - m.services_placed_in_register).toLocaleString()} services on the register have no suburb, or one that does not
        match an ABS suburb name, and are not drawn; search finds them.
        {former > 0 && ` ${former.toLocaleString()} services on the map are named by an enforcement register but are no longer on the National Registers.`}{" "}
        {(m.actions_accounting.on_mapped_services + m.actions_accounting.on_services_off_map).toLocaleString()} of the {m.actions_read.toLocaleString()} published actions read are listed on a service here;
        the <a href="/method#accounting" className="text-ember underline underline-offset-2 hover:no-underline">method page</a> accounts for the rest.
      </p>
      <p className="mt-3">
        Enforcement actions are those published by seven state and territory regulatory authorities and the Australian Government Department of Education. Counts and
        flags use the issue date (for the Australian Government register, the date of effect): an action counts when it was issued {winText}. Older actions still on a register are listed in a service&apos;s detail but not
        counted.
        Each is matched to a service by its service approval number where the register prints one, otherwise by name, and name matches are shown separately.
        Links to StartingBlocks.gov.au, the authoritative record for each service, are made by service name where exactly one StartingBlocks page carries that
        name; otherwise the link opens the StartingBlocks search.
        Registers differ in what they publish and for how long, so counts are not comparable between states.
      </p>
      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">When each source was captured</h3>
      <ul className="mt-2 space-y-0.5 text-mist">
        <li>
          NQS ratings and approved services (National Registers):{" "}
          {data.meta.captured.ratings_checked
            ? `last checked ${fmtDate(data.meta.captured.ratings_checked)}; the copy shown was saved ${fmtDate(data.meta.captured.ratings)} (a check that finds no new version saves no new copy)`
            : fmtDate(data.meta.captured.ratings)}
        </li>
        {Object.entries(data.meta.captured.registers)
          .sort()
          .map(([j]) => (
            <li key={j}>
              {JURISDICTION_LABEL[j] ?? j} enforcement register: {copySaved(data.meta, j)}
              {registerStale(data.meta, j) && <span className="text-ember"> · not refreshed since</span>}
            </li>
          ))}
      </ul>
      <p className="mt-2 text-mist">
        A register&apos;s date is when this site saved the newest copy it uses; where the register was read again after that, the later date is given too. A
        register marked not refreshed since could not be read again after that
        date, so actions the regulator has added since are missing here, and an action it has since changed or removed may still be shown. Check the
        regulator&apos;s own record before relying on an entry from such a register.
      </p>
      <p className="mt-2 text-mist">
        Enforcement actions for the Northern Territory are not collected yet. Services there show their ratings and
        any Australian Government action only.
      </p>
      {(data.meta.actions_withheld ?? 0) > 0 && (
        <p className="mt-2 text-mist">
          Published actions withheld from this site while a record is checked: {data.meta.actions_withheld}. A withheld action is not listed or
          counted here. The regulator&apos;s own register remains the record.
        </p>
      )}
      <h3 className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">Attribution</h3>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-mist">
        {data.meta.attribution.map((a) => (
          <li key={a} className="[overflow-wrap:anywhere]">
            {a}
          </li>
        ))}
      </ul>
      <h3 id="corrections" className="mt-5 font-mono text-[11px] tracking-[0.14em] text-mist uppercase">
        Corrections and right of reply
      </h3>
      <p className="mt-2 text-mist">
        Providers can ask for a correction or send a reply. We aim to answer within 48 hours. Every fact here comes from a published record, so a correction usually means a matching
        error or a record the regulator has since changed or withdrawn: tell us the service or provider approval number and what is wrong.{" "}
        {CORRECTIONS_EMAIL ? (
          <>
            Email{" "}
            <a href={`mailto:${CORRECTIONS_EMAIL}?subject=Correction%20or%20reply`} className="text-ember underline underline-offset-2 hover:no-underline">
              {CORRECTIONS_EMAIL}
            </a>
            .
          </>
        ) : (
          "[Contact to be confirmed before launch.]"
        )}{" "}
        <a href="/corrections" className="text-ember underline underline-offset-2 hover:no-underline">
          How corrections work, and those made so far
        </a>
        .
      </p>
      <p className="mt-3 text-mist">
        More{" "}
        <a href="/about" className="text-ember underline underline-offset-2 hover:no-underline">
          about the project
        </a>
        , and what happens to{" "}
        <a href="/privacy" className="text-ember underline underline-offset-2 hover:no-underline">
          visitors&apos; information
        </a>
        .
      </p>
      <p className="mt-5 font-mono text-[11px] text-mist">
        An independent, non-commercial project. Not affiliated with any government agency or regulator.
      </p>
    </dialog>
  );
}
