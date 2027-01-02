import "./agentOs.css";

export interface ProvenanceSummary {
  trust_floor?: string;
  as_of?: string | null;
  coverage_by_tier?: Record<string, number>;
  conflicting_sources_count?: number;
  simulated_count?: number;
  restricted_issuers?: string[];
  filtered_unentitled_sources?: string[];
  warnings?: string[];
}

/** Compact epistemic provenance bar following DESIGN.md: neutral chips for trust floor and tier counts,
 * amber pills strictly for signals that require human attention (simulated, conflicts, restricted, filtered). */
export function ProvenanceBar({ provenance }: { provenance?: ProvenanceSummary | null }) {
  if (!provenance) return null;
  const tiers = Object.entries(provenance.coverage_by_tier ?? {}).filter(([, n]) => n > 0);
  const alerts: string[] = [];
  if (provenance.simulated_count && provenance.simulated_count > 0) {
    alerts.push(`${provenance.simulated_count} simulated`);
  }
  if (provenance.conflicting_sources_count && provenance.conflicting_sources_count > 0) {
    alerts.push(`${provenance.conflicting_sources_count} source conflict${provenance.conflicting_sources_count === 1 ? "" : "s"}`);
  }
  if (provenance.restricted_issuers && provenance.restricted_issuers.length > 0) {
    alerts.push(`${provenance.restricted_issuers.length} restricted (MNPI)`);
  }
  if (provenance.filtered_unentitled_sources && provenance.filtered_unentitled_sources.length > 0) {
    alerts.push(`${provenance.filtered_unentitled_sources.length} source${provenance.filtered_unentitled_sources.length === 1 ? "" : "s"} filtered`);
  }
  const extraWarnings = (provenance.warnings ?? []).filter(Boolean);

  return (
    <div className="ag-prov-bar" role="region" aria-label="Data provenance">
      <span className="ag-prov-chip">Trust: <b>{provenance.trust_floor ?? "accepted"}</b></span>
      {provenance.as_of && <span className="ag-prov-chip">As of {provenance.as_of}</span>}
      {tiers.map(([tier, count]) => (
        <span key={tier} className="ag-prov-chip">{tier}: <b>{count}</b></span>
      ))}
      {alerts.map((label) => (
        <span key={label} className="ag-prov-alert" data-signal="needs-person">! {label}</span>
      ))}
      {extraWarnings.map((w, i) => (
        <span key={i} className="ag-prov-alert" title={w}>! {w}</span>
      ))}
    </div>
  );
}
