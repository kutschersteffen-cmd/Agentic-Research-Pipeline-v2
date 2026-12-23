// The ESG and climate facts of a held company, as the company panel and the extra columns of the holdings show them.
import type { FileColumn } from "./FigureTable";
import type { Position } from "./figures";
import { formatCount, formatIntensity, formatScore, formatShare } from "./format";
import { inPercent, type WidgetRow } from "./widgets";

type Fact = { id: keyof Position; label: string; text: (position: Position) => string; percent?: boolean; /** Can be a column of the holdings. */ column?: boolean };

const yesOrNo = (value: boolean | null | undefined) => (value == null ? "–" : value ? "Yes" : "No");
const share = (id: "coal" | "oil_gas" | "tobacco" | "weapons" | "green", label: string, column = false): Fact =>
  ({ id, label, text: (p) => formatShare(p[id]), percent: true, column });

export const FACTS: Fact[] = [
  { id: "esg", label: "ESG score", text: (p) => formatScore(p.esg) },
  { id: "esg_e", label: "Environment", text: (p) => formatScore(p.esg_e), column: true },
  { id: "esg_s", label: "Social", text: (p) => formatScore(p.esg_s), column: true },
  { id: "esg_g", label: "Governance", text: (p) => formatScore(p.esg_g), column: true },
  { id: "controversy", label: "Controversy level", text: (p) => formatCount(p.controversy), column: true },
  { id: "norms_violation", label: "Norms violation", text: (p) => yesOrNo(p.norms_violation) },
  { id: "controversial_weapons", label: "Controversial weapons", text: (p) => yesOrNo(p.controversial_weapons) },
  { id: "transition_grade", label: "Transition grade", text: (p) => p.transition_grade ?? "–", column: true },
  { id: "intensity", label: "Carbon intensity", text: (p) => formatIntensity(p.intensity) },
  share("coal", "Coal revenue", true),
  share("oil_gas", "Oil and gas revenue", true),
  share("tobacco", "Tobacco revenue"),
  share("weapons", "Weapons revenue"),
  share("green", "Green revenue", true),
];
export const EXTRA_COLUMNS = FACTS.filter((fact) => fact.column);

export const factColumn = ({ id, label, text, percent }: Fact): FileColumn<WidgetRow> => ({
  label,
  fileLabel: percent ? `${label} (%)` : label,
  figure: id !== "transition_grade",
  text: (row) => text(row.positions[0]),
  value: (row) => {
    const value = row.positions[0][id] ?? null;
    return percent ? inPercent(value as number | null) : (value as number | string | null);
  },
});
