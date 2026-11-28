import type { DeskCompany, DeskSource, DeskSourceKind } from "../types";

export type DeskMode = "quick" | "thorough";

export const STAGE_LABEL: Record<string, string> = {
  pick_sources: "Picked the sources",
  split: "Split the question",
  search: "Searched the reports",
  rank: "Picked the best passages",
  write: "Wrote the answer",
  check: "Checked every figure",
};

const SOURCE_KIND_LABEL: Record<DeskSourceKind, string> = {
  report: "Report",
  upload: "Uploaded report",
  review_value: "Reviewed value",
  xbrl_fact: "XBRL fact",
};

export function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

export function ordinal(n: number): string {
  const suffix = n % 100 >= 11 && n % 100 <= 13 ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${suffix}`;
}

export function sourceKindLabel(kind?: DeskSourceKind | null): string | null {
  return kind ? (SOURCE_KIND_LABEL[kind] ?? null) : null;
}

export function sourceSubtitle(source: DeskSource | undefined, page: number | null): string {
  if (!source) return page !== null ? `Page ${page}` : "";
  if (source.kind === "review_value" || (source.run_id && !source.filename)) {
    return source.run_id ? `Run ${source.run_id}` : "";
  }
  if (source.kind === "xbrl_fact" || (source.form && !source.filename)) {
    return [source.form, source.filed ? `filed ${source.filed}` : ""].filter(Boolean).join(" ");
  }
  const file = source.filename ?? "";
  return page !== null ? (file ? `${file} · Page ${page}` : `Page ${page}`) : file;
}

export function formatCompanySavedMeta(c: DeskCompany): string {
  const base = `${c.reports} reports · ${c.reviewed_values ?? 0} reviewed values`;
  if (c.xbrl_first_year != null && c.xbrl_last_year != null) {
    return `${base} · XBRL facts ${c.xbrl_first_year}–${c.xbrl_last_year}`;
  }
  return base;
}
