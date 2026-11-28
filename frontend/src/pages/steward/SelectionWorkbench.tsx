import { useEffect, useMemo, useState } from "react";
import { getToken } from "../../lib/auth";
import { formatEur } from "../../lib/portfolioMonitor";
import {
  VALID_EXIT_REASON_CODES,
  applyGoRulesProposal,
  buildBatchCommitPayload,
  computeCapacityDelta,
  detectOverlayConflict,
  filterCandidates,
  requiresFourEyes,
  type CapacityBudget,
  type ExitReasonCode,
  type SelectionCandidate,
  type SelectionQueue,
  type StagedDecision,
} from "../../lib/selectionWorkbench";

const QUEUES: { id: SelectionQueue | "all"; label: string }[] = [
  { id: "all", label: "All Queues" },
  { id: "hotspots", label: "Critical Hot-Spots" },
  { id: "new_triggers", label: "New Triggers" },
  { id: "annual_renewal", label: "Annual Renewal" },
  { id: "stalled_escalations", label: "Stalled Escalations" },
  { id: "client_overlays", label: "Client Overlays" },
  { id: "terminations", label: "Terminations" },
];

const DEFAULT_BUDGET: CapacityBudget = {
  max_bilateral_slots: 25,
  current_bilateral_slots: 18,
  current_covered_aum_eur: 1_850_000_000,
  current_covered_emissions_ktco2e: 620,
};

export function SelectionWorkbench() {
  const [candidates, setCandidates] = useState<SelectionCandidate[]>([]);
  const [queue, setQueue] = useState<SelectionQueue | "all">("all");
  const [minExposureM, setMinExposureM] = useState(0);
  const [minGap, setMinGap] = useState(0);
  const [search, setSearch] = useState("");
  const [staged, setStaged] = useState<Record<string, StagedDecision>>({});
  const [feedback, setFeedback] = useState<string | null>(null);

  const budget = DEFAULT_BUDGET;

  useEffect(() => {
    const headers: Record<string, string> = {};
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    fetch("/api/stewardship/lifecycle/candidates", { headers })
      .then((r) => (r.ok ? r.json() : { candidates: [] }))
      .then((payload: { candidates?: SelectionCandidate[] }) => setCandidates(payload.candidates ?? []))
      .catch(() => setCandidates([]));
  }, []);

  const visible = useMemo(
    () =>
      filterCandidates(candidates, {
        queue,
        minExposureEur: minExposureM * 1_000_000,
        minGapScore: minGap,
        search,
      }),
    [candidates, queue, minExposureM, minGap, search],
  );

  const stagedList = useMemo(() => Object.values(staged), [staged]);
  const delta = useMemo(() => computeCapacityDelta(DEFAULT_BUDGET, candidates, stagedList), [candidates, stagedList]);

  function stageProposal(c: SelectionCandidate) {
    setStaged((prev) => ({ ...prev, [c.company_uuid]: applyGoRulesProposal(c) }));
  }

  function updateExitCode(uuid: string, code: ExitReasonCode) {
    setStaged((prev) => {
      const cur = prev[uuid];
      if (!cur) return prev;
      return {
        ...prev,
        [uuid]: {
          ...cur,
          actions: cur.actions.map((a) => ({ ...a, action: "TERMINATE", exit_reason_code: code })),
        },
      };
    });
  }

  async function handleBatchCommit() {
    const payload = buildBatchCommitPayload(stagedList);
    if (!payload.ok) {
      setFeedback(payload.errors.join("; "));
      return;
    }
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    const res = await fetch("/api/stewardship/lifecycle/batch-ratify", {
      method: "POST",
      headers,
      body: JSON.stringify({ company_uuids: payload.company_uuids }),
    });
    setFeedback(res.ok ? `Committed ${payload.company_uuids.length} selection review(s)` : `Commit failed (${res.status})`);
  }

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Selection Workbench — Inclusion, Continuation &amp; Termination</h1>
          <p className="text-sm text-slate-600">
            6-step analyst workflow · GoRules ZEN proposals · Mandatory structured Exit Codes (R7) · Tiered Four-Eyes (R1)
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleBatchCommit()}
          disabled={stagedList.length === 0}
          className="rounded bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
        >
          Batch Commit ({stagedList.length})
        </button>
      </div>

      {/* Live Capacity & Emissions Delta Bar */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className={`rounded-lg border p-3 ${delta.overflowWarning ? "border-rose-300 bg-rose-50" : "border-slate-200 bg-white"}`}>
          <div className="text-xs text-slate-500">Bilateral Capacity Slots</div>
          <div className="mt-1 text-lg font-bold text-slate-900">
            {delta.projectedBilateralSlots} / {budget.max_bilateral_slots}
          </div>
          <div className="text-[11px] text-slate-500">Delta {delta.deltaBilateralSlots >= 0 ? `+${delta.deltaBilateralSlots}` : delta.deltaBilateralSlots}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="text-xs text-slate-500">Covered AUM Delta (EUR)</div>
          <div className="mt-1 text-lg font-bold text-slate-900">{formatEur(delta.deltaCoveredAumEur)}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="text-xs text-slate-500">Financed Emissions Delta</div>
          <div className="mt-1 text-lg font-bold text-slate-900">{delta.deltaCoveredEmissionsKtco2e.toFixed(1)} ktCO2e</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <div className="text-xs text-slate-500">Four-Eyes Approver Required</div>
          <div className="mt-1 text-lg font-bold text-slate-900">{stagedList.filter(requiresFourEyes).length}</div>
        </div>
      </div>

      {feedback && <div className="rounded border border-teal-200 bg-teal-50 p-3 text-xs text-teal-800">{feedback}</div>}

      {/* Queue Tabs + Sliders */}
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
        {QUEUES.map((q) => (
          <button
            key={q.id}
            type="button"
            onClick={() => setQueue(q.id)}
            className={`rounded px-2.5 py-1 font-medium ${queue === q.id ? "bg-slate-900 text-white" : "bg-white text-slate-700 border border-slate-200"}`}
          >
            {q.label}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-1.5">
          Min Exposure: €{minExposureM}M
          <input type="range" min={0} max={250} value={minExposureM} onChange={(e) => setMinExposureM(Number(e.target.value))} />
        </label>
        <label className="flex items-center gap-1.5">
          Min Gap: {minGap}
          <input type="range" min={0} max={100} value={minGap} onChange={(e) => setMinGap(Number(e.target.value))} />
        </label>
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter issuer..."
          className="rounded border border-slate-300 bg-white px-2.5 py-1"
        />
      </div>

      {/* Candidate List */}
      <div className="space-y-2">
        {visible.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
            No candidates match the current queue and EUR/gap filters.
          </div>
        ) : (
          visible.map((c) => {
            const dec = staged[c.company_uuid];
            const conflict = detectOverlayConflict(c);
            return (
              <div key={c.company_uuid} className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-slate-900">
                      {c.issuer_name} <span className="font-normal text-slate-500">({c.sector} · {c.region})</span>
                    </div>
                    <div className="text-xs text-slate-600">
                      Exposure {formatEur(c.exposure_eur)} · Emissions {c.financed_emissions_ktco2e.toFixed(1)} ktCO2e · Max Gap {c.max_programme_gap}
                    </div>
                    {conflict.hasConflict && (
                      <div className="mt-1 inline-block rounded bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                        Client Overlay Conflict (Severity {conflict.severity}): {conflict.mandates.join(", ")}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => stageProposal(c)}
                      className="rounded border border-teal-700 px-2.5 py-1 text-xs font-medium text-teal-800 hover:bg-teal-50"
                    >
                      Apply GoRules Proposal
                    </button>
                    {dec && (
                      <select
                        defaultValue=""
                        onChange={(e) => {
                          if (e.target.value) updateExitCode(c.company_uuid, e.target.value as ExitReasonCode);
                        }}
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      >
                        <option value="">Terminate with Exit Code...</option>
                        {VALID_EXIT_REASON_CODES.map((code) => (
                          <option key={code} value={code}>{code}</option>
                        ))}
                      </select>
                    )}
                  </div>
                </div>
                {dec && (
                  <div className="mt-2 rounded bg-slate-50 p-2 text-xs text-slate-700">
                    Staged: <strong>{dec.proposed_tier}</strong> · {dec.actions.map((a) => `${a.action}(${a.programme_id})`).join(", ")} ·{" "}
                    {requiresFourEyes(dec) ? "Approver Four-Eyes Required" : "Analyst Direct Ratification"}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
