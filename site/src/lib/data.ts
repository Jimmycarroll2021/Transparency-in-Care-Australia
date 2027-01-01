/** Types and loaders for the files that scrapers/build_site_data.py writes to public/data/. */

export type Service = {
  i: number; // place in the list of mapped services; -1: on the register but not on the map, so no sal, x or y
  se: string;
  n: string | null; // null: withheld because it may name an individual
  pr: string | null;
  t: string | null;
  sub: string; // sub and st are empty where the National Registers give no address
  sal: string;
  st: string;
  pc: string | null;
  r: number; // 0 not rated, 1 SIR .. 5 Excellent
  ri: string | null;
  q: string | null; // the ratings of quality areas 1 to 7, one digit each as in r; null: not rated
  x: number;
  y: number;
  a: number; // published actions issued inside the window
  ak: number; // of which matched by approval number
  at: number; // every published action on file, any date
  an: number; // actions with no issue date published
  la: string | null; // latest issue date

  g: string | null;
  live: boolean;
  tr: string | null; // date the approval was last transferred to another provider
  fdc: boolean;
  pn: string | null;
  sb: string | null; // StartingBlocks page path '<public id>/<slug>', matched by service name
};

export type State = {
  code: string;
  name: string;
  rings: number[][];
  services: number;
  byNumber: number; // services with an action in the window matched by approval number
  nameOnly: number; // services whose actions in the window are all matched by name alone
  withActionsEver: number;
};

export type Suburb = { c: string; n: string; s: boolean; rings: number[][] };

/** A suspension's period as its register prints it: start, end, and (ACT) a length where no end is printed. */
export type SuspensionPeriod = [string | null, string | null, string | null];
/** What the register entry says (scrapers/action_detail.py). Null where it prints no reason. */
export type Reason = {
  l?: [string, string[]][]; // laws cited: plain-English label, or the printed heading in quotation marks, and the references
  t?: string; // the register's own words
  q?: 1; // the laws come from sentences, not from a list of laws not followed
  b?: string; // a printed count of breaches that are not named
  o?: string; // the printed outcome, in this site's words
  w?: 1; // withheld here because it may identify a person
};
/** [date, action type, jurisdiction, matched by approval number (1) or name only (0), source URL, period, reason] */
export type Action = [string | null, string, string, 0 | 1, string | null, SuspensionPeriod | null, (Reason | null)?];

export type Provider = { n: string | null; c: number; states: string | null; g: string | null; pa: Action[] };
export type Group = { name: string | null; abn: string; statement: string; period: string; members: string[] };

export type Meta = {
  built_at: string;
  window: { start: string; end: string } | null;
  /** ratings, registers: the day the newest copy in use was saved. ratings_checked: the last daily check, changed or not.
      read: the same as registers, or later for New South Wales, whose unchanged files are not saved again. */
  captured: { ratings: string | null; ratings_checked: string | null; registers: Record<string, string>; read: Record<string, string> };
  records: Record<string, [string, string]>; // each register's first and newest action date
  services_in_register: number; // on the current National Registers
  services_placed_in_register: number; // of those, on the map
  services_placed: number; // on the map, including services no longer on the register
  services_unplaced: Record<string, number>;
  services_with_actions_not_placed: number;
  actions_on_services_not_placed: number;
  actions_withheld?: number;
  actions_read: number; // the sum of actions_accounting
  actions_accounting: {
    on_mapped_services: number;
    on_services_off_map: number;
    on_services_not_shown: number;
    provider_only_mapped: number;
    provider_only_not_mapped: number;
    not_tied: number;
    withheld: number;
  };
  coverage: Record<string, string>;
  ratings: Record<string, string>;
  attribution: string[];
};

export type Atlas = {
  services: Service[]; // on the map
  offMap: Service[]; // on the register but not on the map
  states: State[];
  providers: Record<string, Provider>;
  groups: Record<string, Group>;
  actions: Record<string, Action[]>;
  meta: Meta;
};

const base = `${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/data`;

async function json<T>(name: string): Promise<T> {
  const res = await fetch(`${base}/${name}`);
  if (!res.ok) throw new Error(`${name}: ${res.status}`);
  return res.json() as Promise<T>;
}

export async function loadAtlas(): Promise<Atlas> {
  const [raw, states, providers, groups, actions, meta] = await Promise.all([
    json<{ fields: string[]; rows: unknown[][]; off_map: unknown[][] }>("services.json"),
    json<State[]>("states.json"),
    json<Record<string, Provider>>("providers.json"),
    json<Record<string, Group>>("groups.json"),
    json<Record<string, Action[]>>("actions.json"),
    json<Meta>("meta.json"),
  ]);
  const service = (row: unknown[], i: number) => {
    const s: Record<string, unknown> = { i };
    raw.fields.forEach((f, k) => (s[f] = row[k]));
    return s as Service;
  };
  return { services: raw.rows.map(service), offMap: raw.off_map.map((row) => service(row, -1)), states, providers, groups, actions, meta };
}

export const loadSuburbs = (state: string) => json<Suburb[]>(`suburbs-${state}.json`);

export const RATING_LABEL: Record<number, string> = {
  5: "Excellent",
  4: "Exceeding NQS",
  3: "Meeting NQS",
  2: "Working Towards NQS",
  1: "Significant Improvement Required",
  0: "Not yet rated",
};

/** The seven quality areas of the National Quality Standard, in order. */
export const QUALITY_AREAS = [
  "Educational program and practice",
  "Children's health and safety",
  "Physical environment",
  "Staffing arrangements",
  "Relationships with children",
  "Collaborative partnerships with families and communities",
  "Governance and leadership",
];

/** Ordinal blue ramp for ratings, validated for the dark surface (dataviz validator, --ordinal). */
export const RATING_COLOUR: Record<number, string> = {
  5: "#cce3fd",
  4: "#84b9f3",
  3: "#338ced",
  2: "#2370cd",
  1: "#1a5eb8",
  0: "#63615c",
};

export const ACTION_LABEL: Record<string, string> = {
  condition_imposed: "Condition imposed on approval",
  approval_amended: "Approval amended",
  approval_suspended: "Approval suspended",
  approval_cancelled: "Approval cancelled",
  compliance_notice: "Compliance notice",
  compliance_direction: "Compliance direction",
  emergency_action_notice: "Emergency action notice",
  enforceable_undertaking: "Enforceable undertaking",
  prohibition_notice: "Prohibition notice",
  direction_to_exclude: "Direction to exclude",
  infringement_notice: "Infringement notice",
  show_cause_notice: "Show cause notice",
  prosecution: "Prosecution",
  conviction: "Conviction (Criminal Code)",
  tribunal_proceedings: "Disciplinary proceedings (State Administrative Tribunal)",
  ccs_sanction: "Child Care Subsidy sanction",
  other: "Other published action",
};

export const JURISDICTION_LABEL: Record<string, string> = {
  NSW: "NSW regulatory authority",
  VIC: "Victorian regulatory authority",
  QLD: "Queensland regulatory authority",
  SA: "South Australian regulatory authority",
  WA: "Western Australian regulatory authority",
  TAS: "Tasmanian regulatory authority",
  ACT: "ACT regulatory authority",
  CTH: "Australian Government Department of Education",
};

export const fmtDate = (iso: string | null) => {
  if (!iso) return "date not published";
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" });
};

export const fmtMonth = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-AU", { month: "short", year: "numeric" });

/** What the register prints about how long a suspension runs. No end date is worked out here. */
export const suspensionPeriod = (p: SuspensionPeriod | null) => {
  if (p?.[0] && p[2]) return `Suspended for ${p[2]} commencing ${fmtDate(p[0])}, as the register prints it. This site does not work out the end date.`;
  if (p?.[0] && p[1]) return `Period of suspension printed by the register: ${fmtDate(p[0])} to ${fmtDate(p[1])}.`;
  if (p?.[1]) return `End of suspension printed by the register: ${fmtDate(p[1])}.`;
  return "This site has read no end date for this suspension. It may have ended: check the regulator's record.";
};

/** How far the records of a state's own register run, so that "none found" is never read as "none". */
export const recordsReach = (meta: Meta, st: string) =>
  !st
    ? "The National Registers give no state for this service, so this site cannot say which regulator's records to check."
    : meta.records[st]
      ? `The ${st} regulator's records run to ${fmtDate(meta.records[st][1])} and were last read on ${fmtDate(meta.captured.read[st] ?? null)}; newer actions may not appear.`
      : `The ${st} regulator's actions are not collected yet, so they do not appear here.`;

/** When the newest copy from a register was saved and, if the register was read again after that, when. */
export const copySaved = (meta: Meta, j: string) => {
  const [saved, read] = [meta.captured.registers[j] ?? null, meta.captured.read[j] ?? null];
  return read === saved ? fmtDate(saved) : `${fmtDate(saved)}, and the register last read on ${fmtDate(read)}`;
};

/** A register counts as not refreshed when it was last read over two weeks before the ratings copy was saved. */
export const STALE_AFTER_DAYS = 14;
export const registerStale = (meta: Meta, j: string) => {
  const day = meta.captured.read[j];
  const ref = meta.captured.ratings ?? meta.built_at.slice(0, 10);
  if (!day || !ref) return false;
  const gap = (Date.parse(`${ref}T00:00:00Z`) - Date.parse(`${day}T00:00:00Z`)) / 86_400_000;
  return gap > STALE_AFTER_DAYS;
};
