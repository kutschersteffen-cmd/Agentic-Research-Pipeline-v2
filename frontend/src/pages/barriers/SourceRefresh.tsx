import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../components/Icon";
import { RunProgress } from "../../components/RunProgress";
import { errorDetail } from "../../lib/barrier";

/** What a refresh of the legal sources does and the button that starts it. */
export function SourceRefresh() {
  const { data: coverage, error: coverageError } = useQuery({ queryKey: ["barrier-refresh-coverage"], queryFn: api.getBarrierRefreshCoverage });
  const [refreshRunId, setRefreshRunId] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  async function startRefresh() {
    setRefreshError(null);
    try {
      const { run_id } = await api.startBarrierRefreshRun();
      setRefreshRunId(run_id);
    } catch (e) {
      // 409 when ARP_TRANSITION_BARRIER_REFRESH_ENABLED is off -- the common case.
      setRefreshError(errorDetail(e as Error));
    }
  }

  return (
    <div className="tb-refresh">
      <div className="section-heading">
        <button type="button" onClick={startRefresh}><Icon name="Refresh" />
          Re-check legal sources
        </button>
      </div>
      {coverage && (
        <p className="muted">
          {coverage.automatable} of {coverage.total_sources} sources can be re-checked automatically (
          {coverage.enabled_patterns.join(", ")}). The remaining {coverage.manual} still require manual verification.
        </p>
      )}
      <p className="muted">
        A refresh never rewrites a rating. Anything that looks like a rating change is queued for human review; only
        evidence text and the last-verified date may ever be refreshed automatically.
      </p>
      {(refreshError ?? coverageError) && <p className="error-text" role="alert">{refreshError ?? errorDetail(coverageError!)}</p>}
      {refreshRunId && <RunProgress runId={refreshRunId} runType="transition_barrier_refresh" />}
    </div>
  );
}

