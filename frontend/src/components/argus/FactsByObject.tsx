import { fieldTitle } from "../../lib/fieldNames";
import { useState } from "react";
import { api } from "../../api/client";
import { announce } from "../../lib/announce";
import { valueLabel } from "../../lib/fieldValue";
import { distinctionText, factsByObject, factStatus, featuresNotFound, needsReview } from "../../lib/objectFacts";
import { fieldItemKey } from "../../lib/reviewKeys";
import { useListSearch } from "../../lib/useListSearch";
import type { ExtractedField, ExtractionRecord, ObjectFields } from "../../types";
import { Icon } from "../Icon";
import { apiMessage } from "../../lib/apiError";
import { failedLine, readFirst } from "../../lib/storing";

interface Props {
  record: ExtractionRecord;
  objectFields: ObjectFields;
  onSource: (fact: ExtractedField) => void;
  onDecided: () => Promise<unknown>;
}

/** One company's facts under the results grid, one block per object (spec page-reading-fact-vocabulary, slice 5). */
export function FactsByObject({ record, objectFields, onSource, onDecided }: Props) {
  const [openOnly, setOpenOnly] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState<string[]>([]); // approved here, and a second reviewer has to agree
  const objects = factsByObject(record, objectFields);
  const rows = objects.flatMap((o) => o.facts.map((fact) => ({ fact, text: `${o.name} ${o.type} ${fieldTitle(fact.field_name)}` })));
  const { shown: found, search } = useListSearch(rows, (r) => r.text, "Search objects and features");
  const visible = new Set(found.map((r) => r.fact).filter((f) => !openOnly || needsReview(f)));
  const shown = objects.map((o) => ({ ...o, facts: o.facts.filter((f) => visible.has(f)) })).filter((o) => o.facts.length > 0);
  const notFound = featuresNotFound(record, objectFields);

  async function approve(fact: ExtractedField, itemKey: string) {
    setBusy(itemKey);
    setError("");
    try {
      const { etag } = await readFirst(() => api.getItemContext(record.run_id, itemKey));
      const { state } = await api.decideItem(record.run_id, itemKey, {
        decision: "approve", reason_code: "confirmed", corrected_value: null, correction_citation: null, comment: null, context_etag: etag });
      if (state === "first_done") setWaiting((keys) => [...keys, itemKey]);
      announce(`Approved: ${fieldTitle(fact.field_name)}, ${fact.object_name}`);
      await onDecided();
    } catch (e) {
      setError(failedLine(e, () => `${fieldTitle(fact.field_name)} could not be approved: ${apiMessage(e)}`));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="object-facts" aria-label="Facts by object">
      <h2>Facts by object</h2>
      <p className="muted">{record.name}</p>
      {objects.length > 0 && (
        <div role="group" aria-label="Show facts" className="chips">
          <button type="button" aria-pressed={openOnly} onClick={() => setOpenOnly(!openOnly)}>Needs review</button>
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      {openOnly && !objects.some((o) => o.facts.some(needsReview)) && <p className="muted" role="status">No fact needs review.</p>}
      {search}
      {objects.length > 0 && (
        <div className="scroll-box scroll-groups" role="region" aria-label="Objects" tabIndex={0}>
          {shown.map((o) => (
            <section key={o.key} className="object-block" aria-label={`${o.type}: ${o.name}`}>
              <h3>{o.name} <small className="muted">{o.type}</small></h3>
              <table className="plain-table">
                <thead><tr>{["Feature", "Year", "Value", "Distinction", "Status", "Page"].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
                <tbody>
                  {o.facts.map((f) => {
                    const itemKey = fieldItemKey(record, f);
                    const page = f.citations[0]?.page;
                    return (
                      <tr key={itemKey}>
                        <th scope="row">{fieldTitle(f.field_name)}</th>
                        <td>{(objectFields[f.field_id]?.dated !== false && f.period_end?.slice(0, 4)) || "—"}</td>
                        <td>{f.value == null ? "—" : valueLabel(f)}</td>
                        <td>{distinctionText(f.basis) || "—"}</td>
                        <td>
                          {factStatus(f)}
                          {waiting.includes(itemKey) && needsReview(f) ? <small className="muted"> waiting for a second reviewer</small>
                            : needsReview(f) && <button type="button" className="secondary" disabled={busy !== null} aria-busy={busy === itemKey} onClick={() => void approve(f, itemKey)}><Icon name="Approve" />Approve</button>}
                        </td>
                        <td>{f.citations.length > 0 ? <button type="button" className="link-button" aria-label={`Source of ${fieldTitle(f.field_name)}, ${o.name}`} onClick={() => onSource(f)}>{page ? `p. ${page}` : "Source"}</button> : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </section>
          ))}
        </div>
      )}
      {notFound.length > 0 && <p className="muted">Not found: {notFound.join(", ")}</p>}
    </section>
  );
}
