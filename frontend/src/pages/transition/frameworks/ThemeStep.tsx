import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { Taxonomy } from "../../../types";
import { fieldsOf, frameworksApi, parseList, templatesApi, type Fields, type FrameworkSummary, type FrameworkTemplate } from "../../../lib/frameworks";

export interface StepProps {
  fields: Fields;
  set: (patch: Partial<Fields>) => void;
  locked: boolean;
}

/** A comma-separated text field that stores a list; typing "Power, " keeps the comma until the next word. */
export function ListField({ label, value, locked, onList, bare }: { label: string; value: string[]; locked: boolean; onList: (list: string[]) => void; bare?: boolean }) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => {
    if (parseList(text).join("|") !== value.join("|")) setText(value.join(", "));
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps -- only an outside change (a copy) rewrites what is typed
  const input = <input aria-label={label} value={text} disabled={locked} onChange={(e) => { setText(e.target.value); onList(parseList(e.target.value)); }} />;
  return bare ? input : <label className="field-label">{label}{input}</label>;
}

const SOURCES = [["theme_lab", "From Theme Lab"], ["blank", "Start blank"], ["copy", "Copy a framework"], ["template", "From a template"]] as const;

function TaxonomyList({ picked, onUse }: { picked: string | null | undefined; onUse: (t: Taxonomy) => void }) {
  const taxonomies = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[] });
  if (taxonomies.isPending) return <p className="muted" role="status">Loading the themes…</p>;
  if (taxonomies.isError) return <p className="error-text" role="alert">The themes could not be loaded.</p>;
  return (
    <ul className="fw-pick" aria-label="Theme Lab themes">
      {taxonomies.data.map((t) => (
        <li key={t.taxonomy_id}>
          <span>{t.name}</span>
          <span className="muted">v{t.version}, {t.status}</span>
          <button type="button" className="secondary" aria-pressed={picked === t.taxonomy_id} onClick={() => onUse(t)}>Use</button>
        </li>
      ))}
    </ul>
  );
}

function FrameworkList({ onUse }: { onUse: (f: FrameworkSummary) => void }) {
  const frameworks = useQuery({ queryKey: ["frameworks"], queryFn: frameworksApi.list });
  if (frameworks.isPending) return <p className="muted" role="status">Loading the frameworks…</p>;
  if (frameworks.isError) return <p className="error-text" role="alert">The frameworks could not be loaded.</p>;
  return (
    <ul className="fw-pick" aria-label="Frameworks to copy">
      {frameworks.data.map((f) => (
        <li key={f.framework_id}>
          <span>{f.name}</span>
          <span className="muted">v{f.version}</span>
          <button type="button" className="secondary" onClick={() => onUse(f)}>Use</button>
        </li>
      ))}
    </ul>
  );
}

function TemplateList({ onUse }: { onUse: (t: FrameworkTemplate) => void }) {
  const templates = useQuery({ queryKey: ["framework-templates"], queryFn: templatesApi.list });
  if (templates.isPending) return <p className="muted" role="status">Loading the templates…</p>;
  if (templates.isError) return <p className="error-text" role="alert">The templates could not be loaded.</p>;
  return (
    <ul className="fw-pick" aria-label="Templates">
      {templates.data.map((t) => (
        <li key={t.template_id}>
          <span>{t.name}<small className="muted fw-pick-note">{t.standards.join(", ")}</small></span>
          <button type="button" className="secondary" onClick={() => onUse(t)}>Use</button>
        </li>
      ))}
    </ul>
  );
}

/** Step 1: where the framework comes from, then its name, standards, sectors, regions and unit. `onTemplate` hands the
 * builder the chosen template (or null), whose criteria it creates with the first save. */
export function ThemeStep({ fields, set, locked, onTemplate }: StepProps & { onTemplate: (t: FrameworkTemplate | null) => void }) {
  const source = fields.theme.source ?? "blank";
  const [shown, setShown] = useState<(typeof SOURCES)[number][0]>(source);
  const useTaxonomy = (t: Taxonomy) => set({ theme: { source: "theme_lab", taxonomy_id: t.taxonomy_id, taxonomy_version: t.version }, name: fields.name || t.name });
  const useFramework = async (f: FrameworkSummary) => {
    const copied = fieldsOf(await frameworksApi.get(f.framework_id));
    set({ ...copied, name: fields.name, theme: { source: "copy", framework_id: f.framework_id, version: f.version } });
  };
  const useTemplate = (t: FrameworkTemplate) => {
    set({ theme: { source: "blank" }, name: fields.name || t.name, standards: t.standards, sectors: t.sectors, unit: t.unit });
    onTemplate(t);
  };
  return (
    <>
      {!locked && (
        <div className="fw-switch" role="group" aria-label="Where the theme comes from">
          {SOURCES.map(([id, label]) => (
            <button key={id} type="button" className="secondary" aria-pressed={shown === id}
              onClick={() => { setShown(id); if (id !== "template") onTemplate(null); if (id === "blank") set({ theme: { source: "blank" } }); }}>{label}</button>
          ))}
        </div>
      )}
      {!locked && shown === "theme_lab" && <TaxonomyList picked={fields.theme.taxonomy_id} onUse={useTaxonomy} />}
      {!locked && shown === "copy" && <FrameworkList onUse={useFramework} />}
      {!locked && shown === "template" && <TemplateList onUse={useTemplate} />}
      <div className="fw-fields">
        <label className="field-label">
          Name
          <input value={fields.name} disabled={locked} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label className="field-label">
          Description
          <textarea rows={3} value={fields.description} disabled={locked} onChange={(e) => set({ description: e.target.value })} />
        </label>
        <ListField label="Reference standards" value={fields.standards} locked={locked} onList={(standards) => set({ standards })} />
        <ListField label="Sectors" value={fields.sectors} locked={locked} onList={(sectors) => set({ sectors })} />
        <ListField label="Regions" value={fields.regions} locked={locked} onList={(regions) => set({ regions })} />
        <label className="field-label">
          Main unit
          <input value={fields.unit} disabled={locked} onChange={(e) => set({ unit: e.target.value })} />
        </label>
      </div>
    </>
  );
}
