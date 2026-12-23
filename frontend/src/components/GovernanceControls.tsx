import { useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import type { components } from "../api/schema.gen";
import { needsOther } from "../lib/reviewKeys";
import { useMe } from "../lib/reviewer";
import { errorDetail } from "../lib/themeLayers";

type Workspace = components["schemas"]["ThemeWorkspace"];
type ExportRowInput = components["schemas"]["ExportRow"];
type ExportResult = components["schemas"]["RedactedExportResult"];

interface Props {
  taxonomyId: string;
  initialWorkspace: Workspace;
  companyCount: number;
  exportRows?: ExportRowInput[];
  /** The theme's definition is ratified already, so this review is about its ratings only. */
  themeRatified?: boolean;
}

const STATE_LABEL: Record<string, string> = {
  draft: "Draft",
  in_review: "In Review",
  ratified: "Ratified",
};

/** Four-Eyes workspace governance, mandatory-rationale exposure overrides, and MNPI-redacted export (AC-11, AC-12, AC-20, AC-23). */
export function GovernanceControls({ taxonomyId, initialWorkspace, companyCount, exportRows = [], themeRatified = false }: Props) {
  const me = useMe();
  const [ws, setWs] = useState<Workspace>(initialWorkspace);
  const [companyId, setCompanyId] = useState<string>("");
  const [oldTier, setOldTier] = useState<string>("Medium");
  const [newTier, setNewTier] = useState<string>("High");
  const [rationale, setRationale] = useState<string>("");
  const [mnpi, setMnpi] = useState<boolean>(false);
  const [audience, setAudience] = useState<"public" | "internal">("public");
  const [exportResult, setExportResult] = useState<ExportResult | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const isViewer = !me || me.role === "viewer";
  const isApprover = me?.role === "approver";
  const state = ws.lifecycle_state ?? "draft";
  const taxVersion = ws.taxonomy_version ?? 1;
  const wsVersion = ws.version ?? 0;
  const selfSubmitted = needsOther(me, [ws.submitted_by]);

  async function runAction(fn: () => Promise<Workspace>) {
    setBusy(true);
    setError(null);
    try {
      const updated = await fn();
      setWs(updated);
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitOverride() {
    if (!rationale.trim()) {
      setError("Override rationale is required.");
      return;
    }
    if (!companyId.trim()) {
      setError("Name the company to override.");
      return;
    }
    await runAction(async () =>
      unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/override", {
          params: { path: { taxonomy_id: taxonomyId } },
          body: {
            expected_version: wsVersion,
            company_id: companyId.trim(),
            activity_id: "primary",
            old_tier: oldTier,
            new_tier: newTier,
            rationale: rationale.trim(),
            mnpi,
          },
        }),
      ),
    );
    setRationale("");
  }

  async function runExport() {
    setBusy(true);
    setError(null);
    try {
      const res = unwrap(
        await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/export", {
          params: { path: { taxonomy_id: taxonomyId } },
          body: { audience, rows: exportRows },
        }),
      );
      setExportResult(res);
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }

  const overrides = (ws.override_log ?? []) as Array<{
    override_id?: string;
    company_id?: string;
    old_tier?: string;
    new_tier?: string;
    rationale?: string;
    actor?: string;
    mnpi?: boolean;
  }>;

  return (
    <section aria-label="Workspace governance">
      <h3>Approval and export</h3>
      <p className="muted">
        {me?.approves_own
          ? "Submit it for review here, then ratify it."
          : themeRatified
          ? "The theme's definition is ratified. Its ratings have a review of their own: submit them here; a second person with the approver role then ratifies them."
          : "A theme counts only after a second person has ratified it. Submit it for review here; an approver then ratifies it."}{" "}
        MNPI is non-public,
        price-sensitive information: rows marked MNPI are left out of a public export.
      </p>
      <p className="muted" role="status">
        {themeRatified && "Ratings: "}{STATE_LABEL[state] ?? state} · v{taxVersion}
        {ws.submitted_by ? ` · submitted by ${ws.submitted_by}` : ""}
        {ws.ratified_by ? ` · ratified by ${ws.ratified_by}` : ""}
      </p>

      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}

      {!isViewer && (
        <div className="toolbar">
          {state === "draft" && (
            <button
              type="button"
              disabled={busy || companyCount <= 0} aria-busy={busy}
              onClick={() =>
                void runAction(async () =>
                  unwrap(
                    await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/submit", {
                      params: { path: { taxonomy_id: taxonomyId } },
                      body: { expected_version: wsVersion, company_count: companyCount },
                    }),
                  ),
                )
              }
            >
              Submit for review
            </button>
          )}
          {state === "draft" && companyCount <= 0 && <span className="muted">Nothing to submit yet: the list above has no companies.</span>}
          {state === "in_review" && isApprover && (
            <button
              type="button"
              disabled={busy || selfSubmitted || companyCount <= 0} aria-busy={busy}
              onClick={() =>
                void runAction(async () =>
                  unwrap(
                    await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/ratify", {
                      params: { path: { taxonomy_id: taxonomyId } },
                      body: { expected_version: wsVersion, company_count: companyCount },
                    }),
                  ),
                )
              }
            >
              Ratify v{taxVersion}
            </button>
          )}
          {state === "ratified" && (
            <button
              type="button"
              disabled={busy} aria-busy={busy}
              onClick={() =>
                void runAction(async () =>
                  unwrap(
                    await typedApi.POST("/api/rd-lab/workspaces/{taxonomy_id}/fork", {
                      params: { path: { taxonomy_id: taxonomyId } },
                      body: { expected_version: wsVersion },
                    }),
                  ),
                )
              }
            >
              Fork v{taxVersion + 1} draft
            </button>
          )}
          {state === "in_review" && selfSubmitted && (
            <span className="muted">Four-eyes check: another approver must ratify this submission.</span>
          )}
        </div>
      )}

      {!isViewer && state !== "ratified" && (
        <fieldset>
          <legend>Audited exposure override</legend>
          <div className="toolbar">
            <label className="field-label">
              Company ID
              <input value={companyId} onChange={(e) => setCompanyId(e.target.value)} />
            </label>
            <label className="field-label">
              From tier
              <input value={oldTier} onChange={(e) => setOldTier(e.target.value)} />
            </label>
            <label className="field-label">
              To tier
              <input value={newTier} onChange={(e) => setNewTier(e.target.value)} />
            </label>
            <label className="checkbox-label">
              <input type="checkbox" checked={mnpi} onChange={(e) => setMnpi(e.target.checked)} />
              MNPI restricted
            </label>
          </div>
          <label className="field-label">
            Override rationale
            <input
              aria-label="Override rationale"
              value={rationale}
              placeholder="Cite filing page or verified evidence…"
              onChange={(e) => setRationale(e.target.value)}
            />
          </label>
          <button type="button" disabled={busy} aria-busy={busy} onClick={() => void submitOverride()}>
            Record override
          </button>
        </fieldset>
      )}

      {overrides.length > 0 && (
        <div>
          <h4>Audit trail</h4>
          <ul className="tg-links" aria-label="Override audit trail">
            {overrides.map((entry, idx) => (
              <li key={entry.override_id ?? idx}>
                <strong>{entry.company_id}</strong>: {entry.old_tier} → {entry.new_tier} · {entry.rationale} (
                {entry.actor})
                {entry.mnpi ? " · MNPI" : ""}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="toolbar">
        <label className="field-label">
          Export audience
          <select
            aria-label="Export audience"
            value={audience}
            onChange={(e) => setAudience(e.target.value as "public" | "internal")}
          >
            <option value="public">Public / Client (MNPI redacted)</option>
            <option value="internal">Internal (unredacted)</option>
          </select>
        </label>
        <button type="button" disabled={busy} aria-busy={busy} onClick={() => void runExport()}>
          Export CSV
        </button>
      </div>

      {exportResult && (
        <p className="muted" role="status">
          Exported v{exportResult.taxonomy_version} ({exportResult.audience}) · {exportResult.rows.length} rows
          {exportResult.redacted_count > 0 ? ` · ${exportResult.redacted_count} MNPI rows redacted` : ""}
        </p>
      )}
    </section>
  );
}
