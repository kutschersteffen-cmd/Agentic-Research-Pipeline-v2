import { useEffect, useState } from "react";
import { getToken } from "../../lib/auth";
import { PROGRAMME_IDS, PROGRAMME_LABELS } from "../../lib/portfolioMonitor";
import {
  WAR_ROOM_TABS,
  formatBarrierCell,
  formatEscalationLadder,
  type WarRoomTab,
} from "../../lib/issuerWarRoom";

type WarRoomPayload = {
  company_uuid: string;
  issuer_name: string;
  sector: string | null;
  country: string | null;
  currency: "EUR";
  programmes: string[];
  engagements: {
    engagement_id: string;
    theme: string;
    status: string;
    interaction_class: string;
    voice_eligible: boolean;
    coalition_role: string;
    max_allowed_influence: number;
    current_escalation_step: number;
  }[];
  programme_assessments: {
    assessment_id: string;
    expectation_id: string;
    status: string;
    source_kind: string;
    observed_value: string | null;
  }[];
  voice_assessments: {
    assessment_id: string;
    objective_id: string;
    influence_level: number;
    validation_status: string;
    assessed_by: string;
    validator_name: string | null;
  }[];
  sector_barriers: {
    barriers: {
      jurisdiction: string;
      category: string;
      rating: string;
      confidence: string;
      updated_at: string | null;
    }[];
  };
};

export function IssuerWarRoom({ companyUuid }: { companyUuid?: string }) {
  const [data, setData] = useState<WarRoomPayload | null>(null);
  const [activeTab, setActiveTab] = useState<WarRoomTab>("watchdog");
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    if (!companyUuid) return;
    const headers: Record<string, string> = {};
    const tok = getToken();
    if (tok) headers.Authorization = `Bearer ${tok}`;
    fetch(`/api/stewardship/issuers/${encodeURIComponent(companyUuid)}/warroom`, { headers })
      .then((r) => (r.ok ? r.json() : null))
      .then((payload: WarRoomPayload | null) => setData(payload))
      .catch(() => setData(null));
  }, [companyUuid]);

  const primary = data?.engagements[0] ?? null;
  const ladder = formatEscalationLadder(primary?.current_escalation_step ?? 1);

  return (
    <div className="mx-auto max-w-7xl space-y-5 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            {data?.issuer_name ?? "360° Issuer War-Room"}
          </h1>
          <p className="text-sm text-slate-600">
            {data ? `${data.sector ?? "Sector"} · ${data.country ?? "Region"} · UUID ${data.company_uuid}` : "Select an issuer from Portfolio Monitor or Selection Workbench."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setDrawerOpen((v) => !v)}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          {drawerOpen ? "Close History Drawer" : "4-Tab Historical Record"}
        </button>
      </div>

      {/* 6 Programme Chips */}
      <div className="flex flex-wrap gap-2">
        {PROGRAMME_IDS.map((pid) => {
          const active = (data?.programmes ?? []).includes(pid);
          return (
            <span
              key={pid}
              className={`rounded-full px-3 py-1 text-xs font-medium ${
                active ? "bg-teal-700 text-white" : "bg-slate-100 text-slate-600"
              }`}
            >
              {PROGRAMME_LABELS[pid]} {active ? "✓" : ""}
            </span>
          );
        })}
      </div>

      {/* 6-Step Escalation Ladder */}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
        {ladder.map((step) => (
          <div
            key={step.step}
            className={`rounded border p-2 text-xs ${
              step.state === "active"
                ? "border-teal-600 bg-teal-50 font-semibold text-teal-900"
                : step.state === "completed"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-slate-200 bg-white text-slate-500"
            }`}
          >
            <div>Step {step.step}</div>
            <div className="truncate">{step.label}</div>
          </div>
        ))}
      </div>

      {/* Live Transition Intel Sector Barriers (Rule R8) */}
      {(data?.sector_barriers?.barriers ?? []).length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 text-sm font-semibold text-slate-900">
            Transition Barriers (Rule R8: H = High feasibility · L = Low feasibility)
          </h2>
          <div className="flex flex-wrap gap-2">
            {(data?.sector_barriers?.barriers ?? []).map((b, idx) => {
              const cell = formatBarrierCell(b.rating, b.confidence ?? "Medium", b.updated_at);
              return (
                <div key={`${b.jurisdiction}-${b.category}-${idx}`} className="rounded border border-slate-200 px-2.5 py-1.5 text-xs">
                  <span className="font-medium text-slate-700">{b.jurisdiction} · {b.category}: </span>
                  <span
                    className={`rounded px-1.5 py-0.5 font-semibold ${
                      cell.tone === "emerald"
                        ? "bg-emerald-100 text-emerald-800"
                        : cell.tone === "amber"
                          ? "bg-amber-100 text-amber-800"
                          : "bg-rose-100 text-rose-800"
                    }`}
                  >
                    {cell.rating}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* 5-Tab Workbench */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200 text-xs font-medium">
        {WAR_ROOM_TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setActiveTab(t.id)}
            className={`border-b-2 px-3 py-2 ${
              activeTab === t.id ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4 text-xs text-slate-700">
        {activeTab === "watchdog" && (
          <div>
            Active programme expectation assessments: <strong>{data?.programme_assessments.length ?? 0}</strong> (EXTRACTION / XBRL / PROVIDER / MANUAL).
          </div>
        )}
        {activeTab === "voice" && (
          <div>
            FIR VOICE Assessments: <strong>{data?.voice_assessments.length ?? 0}</strong> · Role Cap:{" "}
            <strong>L{primary?.max_allowed_influence ?? 5}</strong> ({primary?.coalition_role ?? "N/A (Individual)"}).
          </div>
        )}
        {activeTab === "voting" && <div>AGM Conflict Shield linked to canonical SEC Form N-PX vote items.</div>}
        {activeTab === "sparring" && <div>Red-Team Sparring workspace grounded in verified company filings and sector barriers.</div>}
        {activeTab === "brief" && <div>PM 90-Second Executive Brief with Zero-Form Capture commitment logging.</div>}
      </div>

      {drawerOpen && (
        <div className="rounded-lg border border-slate-300 bg-slate-50 p-4 text-xs text-slate-700">
          <strong>Historical Record Drawer</strong> — Full append-only timeline of activities, commitments, ballots, and archived lifecycle events (Rule R7 zero survivorship bias).
        </div>
      )}
    </div>
  );
}
