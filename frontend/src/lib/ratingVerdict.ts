// The verdict and approve screens' reading of a rating result (spec rating-builder-2, slice 4): the sentence, the waterfall and the rule text.
import type { CompanyResult, Draft, RatingResults, RuleBlock } from "./ratingBoard";

/** A company as the screens name it. */
export const companyName = (c: { company: string | null; issuer_ref: string }): string => c.company ?? c.issuer_ref;

/** The verdict screen of one company in one version. */
export const companyVerdictHref = (id: string, v: number, ref: string) => `#/argus/ratings/${encodeURIComponent(id)}/v/${v}/company/${encodeURIComponent(ref)}`;

/** A rule block in words: `cap: Net-zero target is no, at most BB` or `notch: Intensity < 15, down 1 band`. */
export function ruleText(r: RuleBlock, fieldName: string): string {
  const word = (v: RuleBlock["value"]) => (v === true ? "yes" : v === false ? "no" : String(v));
  const cond = r.op === "=" ? `${fieldName} is ${word(r.value)}` : `${fieldName} ${r.op} ${word(r.value)}`;
  return r.type === "cap" ? `cap: ${cond}, at most ${r.at_most}` : `notch: ${cond}, down ${r.bands} band${r.bands === 1 ? "" : "s"}`;
}

/** The applied rules of a company as `rule <n> (<text>)`, in the order they acted. */
export function appliedRules(c: CompanyResult, draft: Draft, names: Record<string, string>): { n: number; text: string; from: string; to: string }[] {
  return c.rules_applied.map((a) => {
    const rule = draft.rules[a.rule - 1];
    return { n: a.rule, text: rule ? ruleText(rule, names[rule.field_id] ?? rule.field_id) : a.type, from: a.from, to: a.to };
  });
}

/** The pillar with the lowest score (ties: the first in definition order); pillars without a score are skipped. */
function weakest(c: CompanyResult, draft: Draft) {
  let low: { name: string; score: number } | null = null;
  for (const p of draft.pillars) {
    const score = c.pillars[p.id]?.score;
    if (score != null && (low === null || score < low.score)) low = { name: p.name, score };
  }
  return low;
}

/** The one sentence of the verdict screen. */
export function verdictSentence(c: CompanyResult, draft: Draft, names: Record<string, string>): string {
  const calc = c.calc_letter ?? "No letter";
  const low = weakest(c, draft);
  const core = low ? `${calc}, because ${low.name} is the weakest pillar (${low.score} of 100)` : `${calc}; no pillar has a score`;
  const rules = appliedRules(c, draft, names);
  const tail = rules.length ? rules.map((r) => `; rule ${r.n} (${r.text}) changed the result`).join("") : "; no rule changed the result";
  const sentence = core + tail;
  return c.override?.status === "approved" ? `${c.override.letter} by override (calculated ${calc}): ${c.override.reason}. ${sentence}` : sentence;
}

/** One bar per scored pillar: its share of the score, with the weights of the pillars that have a score re-normalised; `start` is where the bar begins. */
export function contributions(c: CompanyResult, draft: Draft): { id: string; name: string; points: number; start: number }[] {
  const scored = draft.pillars.filter((p) => c.pillars[p.id]?.score != null);
  const total = scored.reduce((a, p) => a + p.weight, 0);
  let start = 0;
  return scored.map((p) => {
    const points = total ? (c.pillars[p.id].score! * p.weight) / total : 0;
    start += points;
    return { id: p.id, name: p.name, points, start: start - points };
  });
}

/** The latest ratified version other than `version` (the one a version is compared with), or null. */
export function comparedWith(versions: { version: number; status: string }[], version: number): number | null {
  const ratified = versions.filter((v) => v.status === "ratified" && v.version !== version).map((v) => v.version);
  return ratified.length ? Math.max(...ratified) : null;
}

/** Up to five companies above and five below `ref` by score (the results come best score first). */
export function peers(results: RatingResults, ref: string): { above: CompanyResult[]; below: CompanyResult[] } {
  const all = results.companies;
  const at = all.findIndex((c) => c.issuer_ref === ref);
  if (at < 0) return { above: [], below: [] };
  return { above: all.slice(Math.max(0, at - 5), at), below: all.slice(at + 1, at + 6) };
}
