import { useState } from "react";
import { getToken } from "../../lib/auth";
import { formatEur } from "../../lib/portfolioMonitor";
import {
  DEFAULT_POLICY_CONTROLS,
  clampPolicyControls,
  resetPolicyControls,
  type PolicyControls,
} from "../../lib/policySimulator";

type SimResponse = {
  currency: "EUR";
  bilateral_count: number;
  covered_aum_eur: number;
  covered_emissions_ktco2e: number;
  escalation_flags: number;
};

export function PolicySimulator() {
  const [controls, setControls] = useState<PolicyControls>(DEFAULT_POLICY_CONTROLS);
  const [sim, setSim] = useState<SimResponse | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  async function runSimulation(next: PolicyControls) {
    const safe = clampPolicyControls(next);
    setControls(safe);
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    const res = await fetch("/api/stewardship/policies/simulate", {
      method: "POST",
      headers,
      body: JSON.stringify(safe),
    });
    if (res.ok) {
      setSim(await res.json());
    }
  }

  async function stageDraft() {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    const res = await fetch("/api/stewardship/policies/stage-draft", {
      method: "POST",
      headers,
      body: JSON.stringify({
        policy_id: "coverage_rules",
        domain: "coverage",
        graph_json: { controls },
        note: "Staged from Policy Simulator",
      }),
    });
    setStatus(res.ok ? "Draft staged in Postgres (pending Approver Four-Eyes activation)" : `Stage failed (${res.status})`);
  }

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">GoRules Policy Simulator (ZEN 2.0.2)</h1>
          <p className="text-sm text-slate-600">
            Simulate EUR threshold &amp; escalation policy shifts before Approver Four-Eyes activation.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void runSimulation(resetPolicyControls())}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            Reset Defaults
          </button>
          <button
            type="button"
            onClick={() => void stageDraft()}
            className="rounded bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
          >
            Stage Draft RC
          </button>
        </div>
      </div>

      {status && <div className="rounded border border-teal-200 bg-teal-50 p-3 text-xs text-teal-800">{status}</div>}

      <div className="grid grid-cols-1 gap-4 rounded-lg border border-slate-200 bg-white p-4 md:grid-cols-2 text-xs">
        <label className="space-y-1">
          <span className="font-medium text-slate-700">
            Bilateral AUM Threshold: {formatEur(controls.bilateral_aum_threshold_eur)}
          </span>
          <input
            type="range"
            min={10_000_000}
            max={500_000_000}
            step={5_000_000}
            value={controls.bilateral_aum_threshold_eur}
            onChange={(e) => void runSimulation({ ...controls, bilateral_aum_threshold_eur: Number(e.target.value) })}
            className="w-full"
          />
        </label>
        <label className="space-y-1">
          <span className="font-medium text-slate-700">Stalled SLA Days: {controls.stalled_sla_days}d</span>
          <input
            type="range"
            min={30}
            max={365}
            step={15}
            value={controls.stalled_sla_days}
            onChange={(e) => void runSimulation({ ...controls, stalled_sla_days: Number(e.target.value) })}
            className="w-full"
          />
        </label>
        <label className="space-y-1">
          <span className="font-medium text-slate-700">Walk-vs-Talk Gap Trigger: {controls.walk_talk_gap_trigger}</span>
          <input
            type="range"
            min={0}
            max={60}
            value={controls.walk_talk_gap_trigger}
            onChange={(e) => void runSimulation({ ...controls, walk_talk_gap_trigger: Number(e.target.value) })}
            className="w-full"
          />
        </label>
        <div className="flex flex-col justify-center gap-2">
          <label className="flex items-center gap-2 font-medium text-slate-700">
            <input
              type="checkbox"
              checked={controls.auto_flag_chair_vote_step_3}
              onChange={(e) => void runSimulation({ ...controls, auto_flag_chair_vote_step_3: e.target.checked })}
            />
            Auto-flag Chair Vote at Step 3
          </label>
          <label className="flex items-center gap-2 font-medium text-slate-700">
            <input
              type="checkbox"
              checked={controls.hard_capex_alignment_gate}
              onChange={(e) => void runSimulation({ ...controls, hard_capex_alignment_gate: e.target.checked })}
            />
            Hard CapEx Alignment Gate
          </label>
        </div>
      </div>

      {sim && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Projected Bilateral Issuers</div>
            <div className="mt-1 text-xl font-bold text-slate-900">{sim.bilateral_count}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Covered AUM (EUR)</div>
            <div className="mt-1 text-xl font-bold text-slate-900">{formatEur(sim.covered_aum_eur)}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Covered Emissions</div>
            <div className="mt-1 text-xl font-bold text-slate-900">{sim.covered_emissions_ktco2e.toFixed(1)} ktCO2e</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="text-xs text-slate-500">Escalation Flags</div>
            <div className="mt-1 text-xl font-bold text-slate-900">{sim.escalation_flags}</div>
          </div>
        </div>
      )}
    </div>
  );
}
