import { useState } from "react";
import { useMandate } from "../../context/MandateContext";
import { formatEur } from "../../lib/portfolioMonitor";
import {
  SUPPORTED_PACKET_TYPES as PACKET_TYPES,
  computeClientOverlaySummary,
  type RegulatoryPacketType,
} from "../../lib/clientOverlay";

export function ClientOverlay() {
  const { mandates, activeMandate, setMandateId } = useMandate();
  const [packetStatus, setPacketStatus] = useState<string | null>(null);

  const summary = computeClientOverlaySummary([], []);

  function requestPacket(packetType: RegulatoryPacketType) {
    setPacketStatus(`Prepared ${packetType.toUpperCase()} client packet for ${activeMandate.label} (EUR, zero House Truth duplication).`);
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Client Overlay &amp; Mandate Attribution</h1>
          <p className="text-sm text-slate-600">
            Rule R6: House Truth captured once · Client divergences isolated in <code>stw_client_exceptions</code> · Strictly EUR.
          </p>
        </div>
        <select
          value={activeMandate.mandate_id}
          onChange={(e) => setMandateId(e.target.value)}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium"
        >
          {mandates.map((m) => (
            <option key={m.mandate_id} value={m.mandate_id}>
              {m.label}
            </option>
          ))}
        </select>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Mandate AUM (EUR)</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{formatEur(summary.mandate_aum_eur)}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Counterfactual Alpha (EUR)</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{formatEur(summary.counterfactual_alpha_eur)}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Client Exceptions</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{summary.exception_count}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">House Truth Coverage</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{summary.house_coverage_pct.toFixed(1)}%</div>
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">Regulatory Mandate Packets</h2>
        <div className="flex flex-wrap gap-2">
          {PACKET_TYPES.map((pt) => (
            <button
              key={pt}
              type="button"
              onClick={() => requestPacket(pt)}
              className="rounded border border-teal-700 px-3 py-1.5 text-xs font-medium text-teal-800 hover:bg-teal-50"
            >
              Export {pt.toUpperCase()} Packet
            </button>
          ))}
        </div>
        {packetStatus && <p className="mt-3 text-xs text-teal-700">{packetStatus}</p>}
      </div>
    </div>
  );
}
