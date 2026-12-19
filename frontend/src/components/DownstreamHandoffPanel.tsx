import { useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { useMe } from "../lib/reviewer";
import { errorDetail } from "../lib/themeLayers";

type CohortRow = components["schemas"]["CohortRow"];
type StewardshipCohortResult = components["schemas"]["StewardshipCohortResult"];

interface Props {
  taxonomyId: string;
  taxonomyVersion: number;
  rows?: CohortRow[];
}

/** Downstream StewardIQ verified-cohort intake, AC-24 full-column export, and Drivers / Agent IC-memo handoffs. */
export function DownstreamHandoffPanel({ taxonomyId, taxonomyVersion, rows = [] }: Props) {
  const me = useMe();
  const isViewer = !me || me.role === "viewer";
  const [audience, setAudience] = useState<"public" | "internal">("public");
  const [includeNotDisclosed, setIncludeNotDisclosed] = useState<boolean>(true);
  const [campaignName, setCampaignName] = useState<string>("");
  const [result, setResult] = useState<StewardshipCohortResult | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const tidQ = encodeURIComponent(taxonomyId);
  const memoQ = encodeURIComponent(`Draft IC memo for theme ${taxonomyId} v${taxonomyVersion}`);
  const driversHref = result?.handoff_links.drivers_url ?? `#/drivers?taxonomy_id=${tidQ}`;
  const agentMemoHref = result?.handoff_links.agent_memo_url ?? `#/agent?q=${memoQ}`;
  const stewardHref = result?.handoff_links.steward_url ?? `#/steward?taxonomy_id=${tidQ}&version=${taxonomyVersion}`;

  async function buildCohort() {
    setBusy(true);
    setError(null);
    try {
      const res = unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/stewardship-cohort", {
          params: { path: { taxonomy_id: taxonomyId } },
          body: {
            rows,
            allowed_exposures: [],
            include_not_disclosed: includeNotDisclosed,
            audience,
            campaign_name: campaignName.trim(),
          },
        }),
      );
      setResult(res);
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Downstream handoffs and StewardIQ">
      <h3>Downstream handoffs</h3>
      <div className="toolbar">
        <a href={driversHref}>Open in Drivers</a>
        <a href={agentMemoHref}>Draft IC memo in Agent</a>
        <a href={stewardHref}>Open StewardIQ</a>
      </div>

      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}

      {!isViewer && (
        <fieldset>
          <legend>StewardIQ verified cohort intake</legend>
          <div className="toolbar">
            <label className="field-label">
              Campaign name
              <input
                aria-label="Campaign name"
                value={campaignName}
                placeholder={`${taxonomyId} v${taxonomyVersion} Stewardship`}
                onChange={(e) => setCampaignName(e.target.value)}
              />
            </label>
            <label className="field-label">
              Cohort audience
              <select
                aria-label="Cohort audience"
                value={audience}
                onChange={(e) => setAudience(e.target.value as "public" | "internal")}
              >
                <option value="public">Public / Client (MNPI redacted)</option>
                <option value="internal">Internal (unredacted)</option>
              </select>
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={includeNotDisclosed}
                onChange={(e) => setIncludeNotDisclosed(e.target.checked)}
              />
              Include verified Not Disclosed
            </label>
          </div>
          <button type="button" disabled={busy} onClick={() => void buildCohort()}>
            Prepare StewardIQ cohort
          </button>
        </fieldset>
      )}

      {result && (
        <div role="status">
          <p className="muted">
            {result.campaign_name} · {result.eligible.length} verified issuers ready
            {result.excluded_not_yet_run > 0 ? ` · ${result.excluded_not_yet_run} Not Yet Run excluded` : ""}
            {result.excluded_other > 0 ? ` · ${result.excluded_other} other excluded` : ""}
            {result.redacted_count > 0 ? ` · ${result.redacted_count} MNPI redacted` : ""}
          </p>
          {result.eligible.length > 0 && (
            <table className="tl-table" aria-label="StewardIQ verified cohort">
              <thead>
                <tr>
                  <th>Issuer</th>
                  <th>ISIN</th>
                  <th>Exposure</th>
                  <th>Role</th>
                  <th>Provenance</th>
                </tr>
              </thead>
              <tbody>
                {result.eligible.map((m) => (
                  <tr key={m.company_id}>
                    <td>{m.name}</td>
                    <td className="mono">{m.isin || "—"}</td>
                    <td>{m.exposure}</td>
                    <td>{m.role || "—"}</td>
                    <td>{m.provenance || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
