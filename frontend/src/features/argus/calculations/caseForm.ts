import type { CalcCase, CalcInput, CaseBody, CaseInput } from "../../../lib/argusCalculations";

/** What a person has changed for one company and year and not saved yet. An own value stays text until it is saved. */
export type Change = { kind: "pick"; run_id: string; item_key: string } | { kind: "own"; own: string; source: string } | { kind: "leave_out" };
export type Form = { values: Record<string, Change>; parts: Record<string, string>; objects: Record<string, string>; formula: string | null; accepted: string[] };

/** The key of an input in a case: its field, and for another year than the result's `<field>@<year>`. */
export const keyOf = (i: Pick<CalcInput, "field_id" | "year">, year: number) => (i.year === year ? i.field_id : `${i.field_id}@${i.year}`);

const changeOf = (v: CaseInput): Change =>
  v.pick ? { kind: "pick", ...v.pick } : v.own !== undefined && v.own !== null ? { kind: "own", own: String(v.own), source: v.source ?? "" } : { kind: "leave_out" };

export const formOf = (body?: CaseBody): Form => ({
  values: Object.fromEntries(Object.entries(body?.values ?? {}).map(([k, v]) => [k, changeOf(v)])),
  parts: { ...body?.parts }, objects: { ...body?.objects }, formula: body?.formula ?? null, accepted: body?.accepted ?? [],
});

const inputOf = (c: Change): CaseInput => (c.kind === "pick" ? { pick: { run_id: c.run_id, item_key: c.item_key } } : c.kind === "own" ? { own: Number(c.own), source: c.source.trim() } : { leave_out: true });

/** The body the server takes: only what is changed. */
export function bodyOf(f: Form): CaseBody {
  const values = Object.entries(f.values);
  return {
    ...(values.length ? { values: Object.fromEntries(values.map(([k, c]) => [k, inputOf(c)])) } : {}),
    ...(Object.keys(f.parts).length ? { parts: f.parts } : {}),
    ...(Object.keys(f.objects).length ? { objects: f.objects } : {}),
    ...(f.formula?.trim() ? { formula: f.formula.trim() } : {}),
    ...(f.accepted.length ? { accepted: f.accepted } : {}),
  };
}

/** Whether the form says something the server would take: at least one change, and every own value a number with a source. */
export function usable(f: Form): boolean {
  const own = Object.values(f.values).filter((c) => c.kind === "own");
  return Object.keys(bodyOf(f)).length > 0 && own.every((c) => c.own.trim() !== "" && Number.isFinite(Number(c.own)) && c.source.trim() !== "");
}

/** The choice (`parts` or `objects`) of the company's approved case for the year; else that of its nearest earlier year with one, else of its nearest later year (the server's rule). */
function nearest(cases: Pick<CalcCase, "state" | "year" | "body">[], year: number, key: "parts" | "objects"): Record<string, string> {
  const withIt = cases.filter((c) => c.state === "approved" && Object.keys(c.body[key] ?? {}).length).sort((a, b) => a.year - b.year);
  const near = withIt.find((c) => c.year === year) ?? [...withIt].reverse().find((c) => c.year < year) ?? withIt.find((c) => c.year > year);
  return { ...near?.body[key] };
}

export const partsFor = (cases: Pick<CalcCase, "state" | "year" | "body">[], year: number) => nearest(cases, year, "parts");
export const objectsFor = (cases: Pick<CalcCase, "state" | "year" | "body">[], year: number) => nearest(cases, year, "objects");
