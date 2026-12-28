import { CHECK_KEYS, SETTING_ROWS, settingText, type ProposalChange } from "../../../lib/argusProjects";

/** What a workbench variant changes, one line per changed key or review rule. */
export function changeLines(change: ProposalChange, nameOf: (fieldId: string) => string): string[] {
  const fields = Object.entries(change.rules?.fields ?? {}).flatMap(([fid, c]) => [
    ...Object.entries(c.check_config ?? {}).filter(([key]) => key !== "unit_texts").map(([key, v]) => `${nameOf(fid)}: ${CHECK_KEYS.find((k) => k.key === key)?.label ?? key} ${v === null ? "empty" : String(v)}`),
    ...(c.description ? [`${nameOf(fid)}, definition: ${c.description}`] : []),
    ...(c.extraction_instructions ? [`${nameOf(fid)}, instruction: ${c.extraction_instructions}`] : []),
  ]);
  const units: Record<string, string[]> = {}; // what a unit means -> the fields it means it in
  for (const [fid, c] of Object.entries(change.rules?.fields ?? {})) {
    for (const [text, meant] of Object.entries((c.check_config?.unit_texts ?? {}) as Record<string, string>)) (units[`"${text}" means ${meant || "the amount of one year"}`] ??= []).push(nameOf(fid));
  }
  const searches = Object.values(change.rules?.object_types ?? {}).flatMap((t) => (t.search_queries ? [`Search for: ${t.search_queries.join("; ")}`] : []));
  const settings = SETTING_ROWS.flatMap((row) => (change.settings?.[row.key] == null ? [] : [`${row.label}: ${settingText(row, change.settings[row.key])}`]));
  const rules = [...Object.entries(units).map(([what, names]) => `${what}: ${names.join(", ")}`), ...fields, ...searches, ...settings];
  const review = change.review;
  return review ? [...rules, `Sample of automatically accepted values ${review.sample_pct} %`, `Always reviewed: ${review.always_review_fields.map(nameOf).join(", ") || "no field"}`] : rules;
}
