/** Figures for the written pages, read from public/data at build time so they match the map. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Action, Meta } from "./data";

const read = <T>(name: string): T => JSON.parse(readFileSync(join(process.cwd(), "public", "data", name), "utf8")) as T;

export const meta = read<Meta>("meta.json");

const services = read<{ fields: string[]; rows: unknown[][] }>("services.json");
const actions = read<Record<string, Action[]>>("actions.json");
const column = (f: string) => services.fields.indexOf(f);
const mapped = new Set(services.rows.map((r) => r[column("se")] as string));

export const namesWithheld = services.rows.filter((r) => r[column("n")] === null).length;

export type RegisterCount = { actions: number; services: number; byName: number; first: string | null; last: string | null; undated: number };

/** What the map lists from one register, any issue date. */
export function registerCount(code: string): RegisterCount {
  const out: RegisterCount = { actions: 0, services: 0, byName: 0, first: null, last: null, undated: 0 };
  for (const [se, list] of Object.entries(actions)) {
    if (!mapped.has(se)) continue;
    const mine = list.filter((a) => a[2] === code);
    if (mine.length) out.services += 1;
    for (const [date, , , byNumber] of mine) {
      out.actions += 1;
      if (!byNumber) out.byName += 1;
      if (!date) out.undated += 1;
      else {
        if (!out.first || date < out.first) out.first = date;
        if (!out.last || date > out.last) out.last = date;
      }
    }
  }
  return out;
}

export const mappedServicesWithActions = Object.keys(actions).filter((se) => mapped.has(se)).length;
