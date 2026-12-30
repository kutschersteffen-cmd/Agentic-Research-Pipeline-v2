import type { CalcCase, CalcInput, CaseBody, CaseInput } from "../../../lib/argusCalculations";

/** What a person has changed for one company and year and not saved yet. An own value stays text until it is saved. */
export type Change = { kind: "pick"; run_id: string; item_key: string } | { kind: "own"; own: string; source: string } | { kind: "leave_out" };
export type Form = { values: Record<string, Change>; parts: Record<string, string>; formula: string | null; accepted: string[] };

/** The key of an input in a case: its field, and for another year than the result's `<field>@<year>`. */
export const keyOf = (i: Pick<CalcInput, "field_id" | "year">, year: number) => (i.year === year ? i.field_id : `${i.field_id}@${i.year}`);

const changeOf = (v: CaseInput): Change =>
  v.pick ? { kind: "pick", ...v.pick } : v.own !== undefined && v.own !== null ? { kind: "own", own: String(v.own), source: v.source ?? "" } : { kind: "leave_out" };

export const formOf = (body?: CaseBody): Form => ({
  values: Object.fromEntries(Object.entries(body?.values ?? {}).map(([k, v]) => [k, changeOf(v)])),
  parts: { ...body?.parts }, formula: body?.formula ?? null, accepted: body?.accepted ?? [],
});

const inputOf = (c: Change): CaseInput => (c.kind === "pick" ? { pick: { run_id: c.run_id, item_key: c.item_key } } : c.kind === "own" ? { own: Number(c.own), source: c.source.trim() } : { leave_out: true });

/** The body the server takes: only what is changed. */
export function bodyOf(f: Form): CaseBody {
  const values = Object.entries(f.values);
  return {
    ...(values.length ? { values: Object.fromEntries(values.map(([k, c]) => [k, inputOf(c)])) } : {}),
    ...(Object.keys(f.parts).length ? { parts: f.parts } : {}),
    ...(f.formula?.trim() ? { formula: f.formula.trim() } : {}),
    ...(f.accepted.length ? { accepted: f.accepted } : {}),
  };
}

/** Whether the form says something the server would take: at least one change, and every own value a number with a source. */
export function usable(f: Form): boolean {
  const own = Object.values(f.values).filter((c) => c.kind === "own");
  return Object.keys(bodyOf(f)).length > 0 && own.every((c) => c.own.trim() !== "" && Number.isFinite(Number(c.own)) && c.source.trim() !== "");
}

/** The parts of the company's approved case for the year; else those of its nearest earlier year with parts, else of its nearest later year (the server's rule). */
export function partsFor(cases: Pick<CalcCase, "state" | "year" | "body">[], year: number): Record<string, string> {
  const withParts = cases.filter((c) => c.state === "approved" && Object.keys(c.body.parts ?? {}).length).sort((a, b) => a.year - b.year);
  const near = withParts.find((c) => c.year === year) ?? [...withParts].reverse().find((c) => c.year < year) ?? withParts.find((c) => c.year > year);
  return { ...near?.body.parts };
}
