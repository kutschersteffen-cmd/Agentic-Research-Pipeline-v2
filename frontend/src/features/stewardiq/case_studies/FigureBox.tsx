import { useState } from "react";
import { problemLine, type Figure, type FigureChoice, type Problem } from "./caseStudies";
import { Icon } from "../../../components/Icon";

const fmt = (n: number | null, unit: string | null) => (n === null ? "–" : `${n.toLocaleString("en-GB", { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ""}`);

/** The value before and after with its change, and for an editor the form to choose it. */
export function FigureBox({ figure, problems, canEdit, saving, onSave }: {
  figure: Figure | null; problems: Problem[]; canEdit: boolean; saving: boolean; onSave: (choice: FigureChoice | null, done: () => void) => void;
}) {
  const [form, setForm] = useState<{ field: string; basis: string; from: string; to: string } | null>(null);
  const start = () => setForm({ field: figure?.field_id ?? "", basis: figure?.basis ?? "", from: String(figure?.from.year ?? ""), to: String(figure?.to.year ?? "") });
  const mine = problems.filter((p) => p.part === "figure");
  return (
    <div className="cs-part cs-figure" data-part="figure">
      <h3>Before and after</h3>
      {figure && (
        <dl className="cs-figures">
          {[figure.from, figure.to].map((s, i) => (
            <div key={i}><dt>{i === 0 ? "Before" : "After"} {s.year}</dt><dd>{fmt(s.value, s.unit)}<span className="muted">{s.source}</span></dd></div>
          ))}
          <div><dt>Change</dt><dd>{figure.change}</dd></div>
        </dl>
      )}
      {!figure && mine.length === 0 && <p className="muted">No figure chosen.</p>}
      {mine.map((p) => <p key={p.value} className="cs-gap" role="note">{problemLine(p)}</p>)}
      {canEdit && !form && (
        <span className="cs-actions">
          <button type="button" className="secondary" onClick={start}>{figure || mine.length ? "Change figure" : "Choose figure"}</button>
          {(figure || mine.length > 0) && <button type="button" className="secondary" disabled={saving} aria-busy={saving} onClick={() => onSave(null, () => undefined)}><Icon name="Remove" />Remove figure</button>}
        </span>
      )}
      {form && (
        <form className="eng-form" onSubmit={(e) => { e.preventDefault(); onSave({ field_id: form.field.trim(), basis: form.basis.trim(), year_from: Number(form.from), year_to: Number(form.to) }, () => setForm(null)); }}>
          <label>Ledger field<input value={form.field} onChange={(e) => setForm({ ...form, field: e.target.value })} /></label>
          <label>Basis (if the field has several)<input value={form.basis} onChange={(e) => setForm({ ...form, basis: e.target.value })} /></label>
          <label>Year before<input inputMode="numeric" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })} /></label>
          <label>Year after<input inputMode="numeric" value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })} /></label>
          <p className="muted cs-hint">The field id as the ledger has it, for example scope1. A wrong id gives the same "no value" problem as a field without data.</p>
          <button type="submit" disabled={saving || !form.field.trim() || !/^\d{4}$/.test(form.from) || !/^\d{4}$/.test(form.to)} aria-busy={saving}><Icon name="Save" />Save figure</button>
          <button type="button" className="secondary" onClick={() => setForm(null)}>Cancel</button>
        </form>
      )}
    </div>
  );
}
