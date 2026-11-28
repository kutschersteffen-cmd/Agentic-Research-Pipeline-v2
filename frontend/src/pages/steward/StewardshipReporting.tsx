import { useEffect, useState } from "react";
import { getToken } from "../../lib/auth";
import { useMe } from "../../lib/reviewer";
import {
  DEFAULT_LAYER_B_TOGGLES,
  NARRATIVE_FRAMEWORKS,
  buildDerivationProof,
  canRatifyLayerB,
  canRenderInlineApproval,
  runE8StyleCheck,
  type LayerARow,
  type LayerBToggles,
  type NarrativeFramework,
  type ReportingAudience,
} from "../../lib/stewardshipReporting";

type LayerAResponse = {
  audience: ReportingAudience;
  column_count: number;
  row_count: number;
  masked_l3_count: number;
  rows: LayerARow[];
};

export function StewardshipReporting() {
  const me = useMe();
  const role = (me?.role ?? "viewer") as "viewer" | "analyst" | "approver";
  const [layer, setLayer] = useState<"layer_a" | "layer_b">("layer_a");
  const [audience, setAudience] = useState<ReportingAudience>("external");
  const [layerA, setLayerA] = useState<LayerAResponse | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const [framework, setFramework] = useState<NarrativeFramework>("fir_voice");
  const [toggles, setToggles] = useState<LayerBToggles>(DEFAULT_LAYER_B_TOGGLES);
  const [narrative, setNarrative] = useState(
    "During the reporting period, engagements prioritized verified transition milestones across material European holdings.",
  );

  useEffect(() => {
    const headers: Record<string, string> = {};
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    fetch(`/api/stewardship/reporting/layer-a?audience=${audience}`, { headers })
      .then((r) => (r.ok ? r.json() : null))
      .then((payload: LayerAResponse | null) => setLayerA(payload))
      .catch(() => setLayerA(null));
  }, [audience]);

  const e8 = runE8StyleCheck(narrative);
  const ratifyGate = canRatifyLayerB(e8.status, role);
  const showInlineApprove = canRenderInlineApproval(audience, role);

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Dual-Layer FIR VOICE Stewardship Reporting</h1>
          <p className="text-sm text-slate-600">
            Layer A deterministic SQL derivation (52-col External / 53-col Internal Audit) · Layer B Narrative with E8 Style Gate
          </p>
        </div>
        <div className="flex gap-2 text-xs">
          <button
            type="button"
            onClick={() => setLayer("layer_a")}
            className={`rounded px-3 py-1.5 font-medium ${layer === "layer_a" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
          >
            Layer A — Voice Ledger
          </button>
          <button
            type="button"
            onClick={() => setLayer("layer_b")}
            className={`rounded px-3 py-1.5 font-medium ${layer === "layer_b" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
          >
            Layer B — Narrative &amp; E8 Gate
          </button>
        </div>
      </div>

      {layer === "layer_a" ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setAudience("external")}
                className={`rounded px-2.5 py-1 font-medium ${audience === "external" ? "bg-teal-700 text-white" : "bg-white text-slate-700 border border-slate-200"}`}
              >
                External (52 cols · Zero-Leakage)
              </button>
              {role !== "viewer" && (
                <button
                  type="button"
                  onClick={() => setAudience("internal_audit")}
                  className={`rounded px-2.5 py-1 font-medium ${audience === "internal_audit" ? "bg-teal-700 text-white" : "bg-white text-slate-700 border border-slate-200"}`}
                >
                  Internal Audit (53 cols)
                </button>
              )}
            </div>
            <div className="flex items-center gap-3 text-slate-600">
              <span>Columns: <strong>{layerA?.column_count ?? 0}</strong></span>
              <span>Rows: <strong>{layerA?.row_count ?? 0}</strong></span>
              <span>Masked L3+: <strong>{layerA?.masked_l3_count ?? 0}</strong></span>
              <a
                href={`/api/stewardship/reporting/layer-a?audience=${audience}&format=csv`}
                className="rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
              >
                Download CSV
              </a>
            </div>
          </div>

          <div className="space-y-2">
            {(layerA?.rows ?? []).map((row) => {
              const key = `${row.case_id}:${row.objective_id}`;
              const open = expandedId === key;
              const proof = open ? buildDerivationProof(row, audience) : null;
              return (
                <div key={key} className="rounded-lg border border-slate-200 bg-white p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold text-slate-900">{row.issuer_name}</span>
                      <span className="ml-2 text-slate-500">{row.case_id} · {row.objective_id}</span>
                      <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 font-mono">{row.derived_voice_category}</span>
                      <span className="ml-2 text-slate-600">{row.reporting_gate_status}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setExpandedId(open ? null : key)}
                        className="rounded border border-slate-200 px-2 py-0.5 text-slate-700 hover:bg-slate-50"
                      >
                        {open ? "Hide 4-Block Proof" : "4-Block Proof"}
                      </button>
                      {showInlineApprove && row.reporting_gate_status.startsWith("HELD") && (
                        <span className="rounded bg-amber-100 px-2 py-0.5 font-medium text-amber-800">
                          Internal Approver Action Available
                        </span>
                      )}
                    </div>
                  </div>
                  {proof && (
                    <pre className="mt-2 overflow-x-auto rounded bg-slate-50 p-2 text-[11px] text-slate-700">
                      {JSON.stringify(proof, null, 2)}
                    </pre>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <select
              value={framework}
              onChange={(e) => setFramework(e.target.value as NarrativeFramework)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 font-medium"
            >
              {NARRATIVE_FRAMEWORKS.map((fw) => (
                <option key={fw} value={fw}>{fw.toUpperCase()}</option>
              ))}
            </select>
            {(Object.keys(toggles) as (keyof LayerBToggles)[]).map((k) => (
              <label key={k} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={toggles[k]}
                  onChange={(e) => setToggles((prev) => ({ ...prev, [k]: e.target.checked }))}
                />
                {k}
              </label>
            ))}
          </div>

          <textarea
            rows={6}
            value={narrative}
            onChange={(e) => setNarrative(e.target.value)}
            className="w-full rounded border border-slate-300 p-3 font-mono text-xs"
          />

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className={e8.status === "clean" ? "font-medium text-emerald-700" : "font-medium text-rose-700"}>
              E8 Style Check: {e8.status.toUpperCase()} ({e8.flags.length} flag(s))
            </div>
            <button
              type="button"
              disabled={!(typeof ratifyGate === "boolean" ? ratifyGate : ratifyGate.allowed)}
              title={(typeof ratifyGate === "object" && ratifyGate.reason) || "Ratify Layer B"}
              className="rounded bg-teal-700 px-3 py-1.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
            >
              Ratify &amp; Stamp Report Run
            </button>
          </div>
          {e8.flags.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-rose-700">
              {e8.flags.map((f, idx) => (
                <li key={`${f.category}-${idx}`}>
                  <strong>[{f.category}]</strong> &ldquo;{f.phrase}&rdquo; — {f.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
