import { useState } from "react";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { useListChange } from "./api";
import { isComplete, type Listed, type ThemeId } from "./engagementList";
import { ThemePick } from "./ThemePick";
import { Icon } from "../../../components/Icon";

type Props = { year: number; company: Listed; onSaved: () => void; onCancel: () => void; onClose: () => void };

/** The themes of a listed company; without a reason nothing can be saved. */
export function ChangeThemes({ year, company, onSaved, onCancel, onClose }: Props) {
  const [form, setForm] = useState({ themes: company.themes as ThemeId[], individual_theme: company.individual_theme ?? "", reason: "" });
  const save = useListChange(year);
  const submit = () => save.mutate(
    { kind: "themes", company: company.company_uuid, body: form }, { onSuccess: onSaved });
  return (
    <SidePanel title="Change themes" tab="Themes" onClose={onClose}>
      <form className="co-form dk-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <h3>{company.name}</h3>
        <ThemePick value={form} onChange={setForm} />
        <label className="field-label">Why the change
          <textarea rows={3} placeholder="Needed before you can save" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
        </label>
        <p className="muted">The themes before stay in the history.</p>
        {save.isError && <p className="error-text" role="alert">{detailOf(save.error)}</p>}
        <div className="row-actions">
          <button type="submit" className="btn-primary" disabled={!isComplete(form) || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
          <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
        </div>
      </form>
    </SidePanel>
  );
}
