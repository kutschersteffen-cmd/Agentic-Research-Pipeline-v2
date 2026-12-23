import { useState } from "react";
import { api } from "../api/client";
import { errorDetail } from "../lib/themeLayers";
import { graphUrl } from "../lib/themeGraphView";
import type { ActivityDefinition, Taxonomy } from "../types";
import { ActivityTable } from "./ActivityTable";
import { FileLink } from "./FileLink";
import { TaxonomySchemaLine } from "./TaxonomySchemaLine";

/** Step 1 of a theme: the activity editor, the standards mapping and every version of the taxonomy. */
export function TaxonomyStepActivities({ latest, versions, activities, onActivities, onChange, descoped, onDescope, selectedId, onSelect }: {
  latest: Taxonomy;
  versions: Taxonomy[];
  activities: ActivityDefinition[];
  onActivities: (a: ActivityDefinition[]) => void;
  onChange: () => void;
  descoped: ReadonlySet<string>;
  onDescope: (id: string) => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [notes, setNotes] = useState("Manual edit.");
  const [useSampleIo, setUseSampleIo] = useState(false);
  const [useSampleStandards, setUseSampleStandards] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mappedLine, setMappedLine] = useState<string | null>(null);
  const id = latest.taxonomy_id;

  async function run(call: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMappedLine(null);
    try {
      await call();
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }
  const save = () => run(async () => {
    await api.newTaxonomyVersion(id, { theme: { ...latest.theme, activities }, source_notes: notes });
    onChange();
  });
  const map = () => run(async () => {
    const saved = (await api.mapStandards(id, { version: latest.version, use_sample_io: useSampleIo, use_sample_standards: useSampleStandards })) as Taxonomy;
    onActivities(saved.theme.activities);
    setMappedLine(`Standards mapped and saved as v${saved.version}.`);
    onChange();
  });

  return (
    <>
      <p className="muted">{latest.source_notes}</p>
      <ActivityTable activities={activities} descoped={descoped} selectedId={selectedId} editingId={editingId} onSelect={onSelect} onEdit={setEditingId} onDescope={onDescope} onChange={onActivities} />
      <label className="field-label">
        Version notes
        <input value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <div className="toolbar">
        <button onClick={save} disabled={busy} aria-busy={busy}>
          {latest.status === "ratified" ? `Start version ${latest.version + 1}` : "Save as new version"}
        </button>
      </div>
      <div className="toolbar">
        <label className="checkbox-label">
          <input type="checkbox" checked={useSampleIo} onChange={(e) => setUseSampleIo(e.target.checked)} />
          sample input-output model (for ISIC classification)
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={useSampleStandards} onChange={(e) => setUseSampleStandards(e.target.checked)} />
          sample NACE/NAICS/SIC/GICS reference data
        </label>
        <button onClick={map} disabled={busy} aria-busy={busy}>Map to NACE / NAICS / SIC / GICS</button>
        <FileLink url={api.standardsCsvUrl(id)} name={`${id}_standards.csv`}>Export standards CSV</FileLink>
      </div>
      <p className="help-text">
        Uses configured ARP_NACE_CROSSWALK_PATH / ARP_NAICS_CROSSWALK_PATH / ARP_SIC_CROSSWALK_PATH /
        ARP_GICS_REFERENCE_PATH by default; check the sample boxes to use the bundled illustrative data
        instead. Saves a new taxonomy version. <strong>The bundled GICS data below sector level is an
        unverified, LLM-reconstructed approximation of the licensed MSCI/S&amp;P structure</strong> --
        fine for testing this pipeline, not for citing. Supply a verified ARP_GICS_REFERENCE_PATH
        before relying on sub-industry-level GICS output.
      </p>
      {mappedLine && <p className="status-text" role="status">{mappedLine}</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      <h3>Versions</h3>
      <ul className="plain-list" aria-label="Versions">
        {[...versions].sort((a, b) => b.version - a.version).map((v) => (
          <li key={v.version}>
            <strong>v{v.version} · {v.status}</strong> <a href={graphUrl(v.taxonomy_id, v.version)}>Graph</a>
            <TaxonomySchemaLine taxonomy={v} />
          </li>
        ))}
      </ul>
    </>
  );
}
