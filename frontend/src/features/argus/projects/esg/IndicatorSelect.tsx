import type { Project, ProjectMatrix } from "../../../../types";
import type { Company, Field } from "../compare";

/** What a comparison view gets: the values, the indicator chosen in the address, and how to change the address. */
export interface ViewProps {
  project: Project;
  matrix: ProjectMatrix;
  field: Field;
  year: number | null;
  go: (change: Record<string, string>) => void;
  companyHref: (company: Company) => string;
}

export function YearSelect({ years, year, go }: { years: number[]; year: number; go: ViewProps["go"] }) {
  return (
    <label className="aprj-sector">
      <span className="muted">Year</span>
      <select value={year} onChange={(e) => go({ year: e.target.value })}>{years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
    </label>
  );
}

export function IndicatorSelect({ matrix, field, go }: Pick<ViewProps, "matrix" | "field" | "go">) {
  return (
    <label className="aprj-sector">
      <span className="muted">Indicator</span>
      <select value={field.field_id} onChange={(e) => go({ field: e.target.value })}>{matrix.fields.map((f) => <option key={f.field_id} value={f.field_id}>{f.name}</option>)}</select>
    </label>
  );
}
