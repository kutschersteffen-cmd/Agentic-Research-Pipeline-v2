import { FileLink } from "../../../components/FileLink";
import { criteriaCount, type Fields, type Framework } from "../../../lib/frameworks";
import { referenceLibraryApi } from "../../../lib/referenceLibrary";
import type { Me } from "../../../lib/reviewKeys";

const ESMA_FIELDS: Array<{ key: keyof NonNullable<Fields["esma_disclosures"]>; label: string; placeholder: string }> = [
  { key: "objective", label: "Objective & Scope", placeholder: "e.g. Assess 1.5°C transition plan credibility across high-emitting sectors." },
  { key: "methodology_version", label: "Methodology Version", placeholder: "e.g. v2.0 (2026 Annual Cycle)" },
  { key: "data_sources", label: "Primary Data Sources", placeholder: "e.g. Audited CSRD/IFRS S2 filings, TPI MQ v6.0, EC Taxonomy Compass." },
  { key: "limitations", label: "Limitations & Assumptions", placeholder: "e.g. Scope 3 Cat. 15 relies on sector averages where unreported." },
  { key: "update_frequency", label: "Review & Update Frequency", placeholder: "e.g. Annual review + ad-hoc update on material M&A or restatement." },
  { key: "conflict_statement", label: "Conflicts of Interest", placeholder: "e.g. Zero issuer-paid fees; independent institutional research." },
];

/** Step 6: ESMA Annex III disclosures, Methodology Spec (.md) export, and Four-Eyes ratification decision box. */
export function RatifyStep({ fields, version, me, schemaName, busy, error, act, set, locked }: {
  fields: Fields;
  version: Framework | null;
  me: Me | null;
  schemaName: string | undefined;
  busy: boolean;
  error: string | null;
  act: (what: "submit" | "ratify" | "return") => void;
  set?: (patch: Partial<Fields>) => void;
  locked?: boolean;
}) {
  const status = version?.status ?? "draft";
  const mine = !version || version.author === me?.user_id;
  const summary = `${fields.name || "New framework"} v${version?.version ?? 1}: schema ${schemaName ?? "none"}, ${version ? criteriaCount(version.pillars) : 0} barrier criteria, ${fields.scoring.rules.length} rules.`;

  const esma = fields.esma_disclosures ?? {
    objective: "", methodology_version: "", data_sources: "", limitations: "", update_frequency: "", conflict_statement: "",
  };
  const filled = ESMA_FIELDS.filter((f) => Boolean(esma[f.key]?.trim())).length;
  const readinessPct = Math.round((filled / ESMA_FIELDS.length) * 100);
  const canEditEsma = Boolean(set) && !locked;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <section className="card fw-decision" aria-label="Ratify and publish" data-box="decision">
        <p>{summary}</p>
        <div className="fw-actions" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          {status === "draft" && mine && me && me.role !== "viewer" && (
            <button type="button" disabled={busy} onClick={() => act("submit")}>Submit for ratification</button>
          )}
          {status === "draft" && !mine && <p className="muted">This draft belongs to {version?.author}.</p>}
          {status === "to_ratify" && me?.role === "approver" && !mine && (
            <>
              <button type="button" disabled={busy} onClick={() => act("ratify")}>Ratify</button>
              <button type="button" className="secondary" disabled={busy} onClick={() => act("return")}>Return to author</button>
            </>
          )}
          {status === "to_ratify" && !(me?.role === "approver" && !mine) && <p>Waiting for a second person to ratify.</p>}
          {status === "live" && version && <p>Live since {version.ratified_at?.slice(0, 10)}, ratified by {version.ratified_by}.</p>}
          {status === "retired" && <p className="muted">This version is retired; a newer one is live.</p>}
          {version && (
            <FileLink className="button-link secondary" url={referenceLibraryApi.specMdUrl(version.framework_id, version.version)} name={`${version.framework_id}-spec.md`}>
              Export Spec (.md)
            </FileLink>
          )}
        </div>
        {error && <p className="error-text" role="alert">{error}</p>}
      </section>

      <section className="card" aria-label="ESMA Annex III Disclosures">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, marginBottom: 8 }}>
          <h2 style={{ margin: 0 }}>ESMA Annex III Governance Disclosures</h2>
          <span className="muted" style={{ fontSize: 12 }}>
            Optional: <strong>{filled}/{ESMA_FIELDS.length} ({readinessPct}%)</strong>
          </span>
        </div>
        <div
          role="progressbar"
          aria-label="ESMA Annex III readiness"
          aria-valuenow={readinessPct}
          aria-valuemin={0}
          aria-valuemax={100}
          style={{ height: 6, background: "var(--arp-line)", borderRadius: 2, overflow: "hidden", marginBottom: 12 }}
        >
          <div style={{ width: `${readinessPct}%`, height: "100%", background: "var(--arp-run)" }} />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 10 }}>
          {ESMA_FIELDS.map((item) => (
            <label key={item.key} className="field-label">
              {item.label}
              <textarea
                aria-label={item.label}
                rows={2}
                placeholder={canEditEsma ? item.placeholder : "Not documented"}
                disabled={!canEditEsma}
                value={esma[item.key] ?? ""}
                onChange={(e) => set?.({ esma_disclosures: { ...esma, [item.key]: e.target.value } })}
              />
            </label>
          ))}
        </div>
      </section>
    </div>
  );
}
