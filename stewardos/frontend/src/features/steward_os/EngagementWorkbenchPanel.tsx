import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ActorKey,
  apiRequest,
  EngagementItem,
  KPIPoint,
} from "../../api/typedClient";
import { ThematicUniverseBuilder } from "./ThematicUniverseBuilder";

interface GapBriefingResponse {
  briefing: {
    issuer_name: string;
    ticker: string;
    selection_rationale: string[];
    historical_against_votes: string[];
    performance_gaps: Array<{
      area: string;
      current: string;
      benchmark_or_target: string;
      follow_up: string;
    }>;
    derived_outreach: {
      interaction_type: string;
      subject: string;
      body: string;
    };
  };
}

function KPILineChart({
  title,
  unit,
  points,
  targetValue,
  strokeVar,
}: {
  title: string;
  unit: string;
  points: KPIPoint[];
  targetValue?: number | null;
  strokeVar: string;
}) {
  if (!points || points.length === 0) return null;
  const vals = points.map((p) => p.value);
  if (targetValue !== undefined && targetValue !== null) vals.push(targetValue);
  const minV = Math.min(...vals) * 0.85;
  const maxV = Math.max(...vals) * 1.15 || 1;
  const W = 280;
  const H = 104;
  const padX = 26;
  const padY = 18;

  const xAt = (i: number) =>
    points.length === 1 ? W / 2 : padX + (i / (points.length - 1)) * (W - 2 * padX);
  const yAt = (v: number) =>
    H - padY - ((v - minV) / Math.max(0.001, maxV - minV)) * (H - 2 * padY);

  const polyline = points.map((p, i) => `${xAt(i)},${yAt(p.value)}`).join(" ");

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 4 }}>
        <span className="sos-label">{title}</span>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 13 }}>
          <b>{points[points.length - 1].value}</b> {unit}
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: 104, display: "block" }}>
        {targetValue !== undefined && targetValue !== null && (
          <>
            <line
              x1={padX}
              x2={W - padX}
              y1={yAt(targetValue)}
              y2={yAt(targetValue)}
              stroke="var(--arp-amber)"
              strokeDasharray="4 3"
              strokeWidth={1.2}
            />
            <text x={W - padX} y={yAt(targetValue) - 4} textAnchor="end" fill="var(--arp-amber)" fontSize={9.5}>
              Target {targetValue}
            </text>
          </>
        )}
        <polyline fill="none" stroke={strokeVar} strokeWidth={2} points={polyline} />
        {points.map((p, i) => (
          <g key={p.period_end}>
            <circle cx={xAt(i)} cy={yAt(p.value)} r={3} fill={strokeVar} />
            <text x={xAt(i)} y={yAt(p.value) - 6} textAnchor="middle" fill="var(--arp-ink)" fontSize={9.5}>
              {p.value}
            </text>
            <text x={xAt(i)} y={H - 3} textAnchor="middle" fill="var(--arp-ink3)" fontSize={9.5}>
              {p.period_end.slice(0, 4)}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

interface Props {
  actor: ActorKey;
  onStaged: () => void;
}

export function EngagementWorkbenchPanel({ actor, onStaged }: Props) {
  const [subTab, setSubTab] = useState<"lifecycle" | "universe">("lifecycle");
  const [selectedEngId, setSelectedEngId] = useState<string | null>(null);
  const [counterparties, setCounterparties] = useState("CFO, Head of Sustainability");
  const [callNotes, setCallNotes] = useState(
    "CFO agreed to publish audited capex alignment in Q4 2026 and committed to raise transition plan score to >= 65 by 2027."
  );
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [gapBriefing, setGapBriefing] = useState<GapBriefingResponse["briefing"] | null>(null);

  const qc = useQueryClient();

  const engagementsQ = useQuery({
    queryKey: ["engagements"],
    queryFn: () => apiRequest<EngagementItem[]>("/v1/engagements", {}, actor),
  });

  const allEngs = engagementsQ.data ?? [];
  const upcomingEngs = allEngs.filter((e) => Boolean(e.next_scheduled_date) && e.stage !== "CLOSED");
  const openEngs = allEngs.filter((e) => e.stage !== "CLOSED");
  const closedEngs = allEngs.filter((e) => e.stage === "CLOSED");

  const activeEng =
    openEngs.find((e) => e.engagement_id === selectedEngId) ?? openEngs[0] ?? allEngs[0] ?? null;

  const advanceStage = useMutation({
    mutationFn: ({ id, stage }: { id: string; stage: string }) =>
      apiRequest(
        `/v1/kinetic/engagements/${id}/advance`,
        { method: "POST", body: JSON.stringify({ target_stage: stage, note: "Advanced via Engagement Workbench" }) },
        actor
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["engagements"] });
      setStatusMsg("Engagement milestone updated and recorded in stewardship_audit_log.");
    },
  });

  const generateGapBriefing = useMutation({
    mutationFn: ({
      issuerId,
      stageBriefing,
      stageOutreach,
    }: {
      issuerId: string;
      stageBriefing: boolean;
      stageOutreach: boolean;
    }) =>
      apiRequest<GapBriefingResponse>(
        `/v1/engagements/${issuerId}/gap-briefing?stage_briefing=${stageBriefing}&stage_outreach=${stageOutreach}`,
        { method: "POST" },
        actor
      ),
    onSuccess: (data, vars) => {
      setGapBriefing(data.briefing);
      if (vars.stageBriefing || vars.stageOutreach) {
        qc.invalidateQueries({ queryKey: ["staged-actions"] });
        onStaged();
      }
    },
  });

  const stageDocExtraction = useMutation({
    mutationFn: (engId: string) =>
      apiRequest(
        `/v1/staged-actions/doc-extraction/${engId}`,
        {
          method: "POST",
          body: JSON.stringify({
            interaction_type: "MANAGEMENT_CALL",
            counterparties,
            raw_notes: callNotes,
          }),
        },
        actor
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["staged-actions"] });
      onStaged();
    },
  });

  const commitInteraction = useMutation({
    mutationFn: (engId: string) =>
      apiRequest<{ commitments_created: unknown[] }>(
        `/v1/kinetic/engagements/${engId}/interactions`,
        {
          method: "POST",
          body: JSON.stringify({
            interaction_type: "MANAGEMENT_CALL",
            counterparties,
            summary: callNotes,
            auto_extract_commitments: true,
          }),
        },
        actor
      ),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["engagements"] });
      setStatusMsg(
        `Logged interaction with ${data.commitments_created.length} extracted commitment(s) in audit ledger.`
      );
    },
  });

  return (
    <div>
      <div className="sos-tab-strip">
        <button
          className={`sos-tab ${subTab === "lifecycle" ? "active" : ""}`}
          onClick={() => setSubTab("lifecycle")}
        >
          Lifecycle (Upcoming · Open · Closed)
        </button>
        <button
          className={`sos-tab ${subTab === "universe" ? "active" : ""}`}
          onClick={() => setSubTab("universe")}
        >
          Thematic Universe Builder & Set Merge
        </button>
      </div>

      {subTab === "universe" && <ThematicUniverseBuilder actor={actor} />}

      {subTab === "lifecycle" && (
        <div>
          {/* 1. UPCOMING ENGAGEMENTS */}
          <div className="sos-section">
            <h3 className="sos-section-title">
              <span>Upcoming engagements ({upcomingEngs.length})</span>
              <span className="sos-status sos-text-amber">
                <span className="sos-dot sos-dot-amber" />
                Scheduled calls
              </span>
            </h3>
            <div className="sos-table-wrap">
              <table className="sos-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Company</th>
                    <th>Thematic Program</th>
                    <th>Agenda</th>
                  </tr>
                </thead>
                <tbody>
                  {upcomingEngs.map((ue) => (
                    <tr
                      key={ue.engagement_id}
                      style={{ cursor: "pointer" }}
                      onClick={() => {
                        setSelectedEngId(ue.engagement_id);
                        setGapBriefing(null);
                      }}
                    >
                      <td style={{ fontFamily: "var(--font-mono)", color: "var(--arp-amber)" }}>
                        {ue.next_scheduled_date}
                      </td>
                      <td style={{ fontWeight: 500 }}>
                        <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                          {ue.ticker}
                        </span>{" "}
                        {ue.issuer_name}
                      </td>
                      <td style={{ color: "var(--arp-ink2)" }}>{ue.thematic_program}</td>
                      <td>{ue.next_scheduled_agenda}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 2. OPEN ENGAGEMENT OBJECTIVES */}
          <div className="sos-section">
            <div className="sos-split">
              <div className="sos-master">
                <div className="sos-label" style={{ marginBottom: 8 }}>
                  Open objectives ({openEngs.length})
                </div>
                <div className="sos-list">
                  {openEngs.map((e) => (
                    <button
                      key={e.engagement_id}
                      className={`sos-list-row ${activeEng?.engagement_id === e.engagement_id ? "selected" : ""}`}
                      onClick={() => {
                        setSelectedEngId(e.engagement_id);
                        setGapBriefing(null);
                        setStatusMsg(null);
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                        <span style={{ fontWeight: 500 }}>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                            {e.ticker}
                          </span>{" "}
                          {e.issuer_name}
                        </span>
                        <span className={`sos-dot ${e.escalation_triggered ? "sos-dot-red" : "sos-dot-green"}`} />
                      </div>
                      <div className="sos-sub" style={{ fontSize: 12 }}>
                        {e.thematic_program} · {e.stage}
                      </div>
                    </button>
                  ))}
                </div>
              </div>

              {activeEng && (
                <div className="sos-detail">
                  <div className="sos-section">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                      <div>
                        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 600 }}>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                            {activeEng.ticker}
                          </span>{" "}
                          {activeEng.theme}
                        </h2>
                        <div className="sos-sub" style={{ marginTop: 4 }}>{activeEng.objective}</div>
                      </div>
                      <button
                        className="sos-btn-primary"
                        onClick={() =>
                          generateGapBriefing.mutate({
                            issuerId: activeEng.issuer_id,
                            stageBriefing: false,
                            stageOutreach: false,
                          })
                        }
                      >
                        Generate Gap Briefing & Outreach
                      </button>
                    </div>

                    <dl className="sos-kv" style={{ marginTop: 14 }}>
                      <dt>Program</dt>
                      <dd>{activeEng.thematic_program}</dd>
                      <dt>Selection rationale</dt>
                      <dd>{activeEng.selection_rationale}</dd>
                      <dt>Current stage</dt>
                      <dd>
                        <span className="sos-status">
                          <span className={`sos-dot ${activeEng.escalation_triggered ? "sos-dot-red" : "sos-dot-green"}`} />
                          {activeEng.stage} ({activeEng.priority_tier} · {activeEng.lead_analyst})
                        </span>
                      </dd>
                    </dl>

                    {activeEng.allowed_next_stages.length > 0 && (
                      <div style={{ marginTop: 12, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                        <span className="sos-label">Advance milestone:</span>
                        {activeEng.allowed_next_stages.map((st) => (
                          <button
                            key={st}
                            className="sos-btn-ghost"
                            onClick={() => advanceStage.mutate({ id: activeEng.engagement_id, stage: st })}
                          >
                            {st}
                          </button>
                        ))}
                      </div>
                    )}
                    {statusMsg && (
                      <div className="sos-sub sos-text-teal" style={{ marginTop: 8 }}>{statusMsg}</div>
                    )}
                  </div>

                  {/* Per-Objective Performance & KPI Trajectories */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">Performance against engagement objectives (central ledger)</h3>
                    <div style={{ display: "grid", gap: 12, marginBottom: 18 }}>
                      {activeEng.commitments.map((c) => {
                        const pct =
                          c.target_value && c.latest_kpi_value !== null
                            ? Math.min(100, Math.round((c.latest_kpi_value / c.target_value) * 100))
                            : 50;
                        return (
                          <div key={c.id}>
                            <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap", fontSize: 13.5 }}>
                              <span>
                                <span className="sos-status" style={{ marginRight: 8 }}>
                                  <span
                                    className={`sos-dot ${
                                      c.status === "MET"
                                        ? "sos-dot-green"
                                        : c.status === "MISSED"
                                          ? "sos-dot-red"
                                          : "sos-dot-amber"
                                    }`}
                                  />
                                  {c.status}
                                </span>
                                {c.description}
                              </span>
                              <span style={{ fontFamily: "var(--font-mono)", fontSize: 12.5 }}>
                                {c.latest_kpi_value ?? "—"} / {c.target_value ?? "—"} ({pct}%)
                              </span>
                            </div>
                            <div style={{ height: 4, background: "var(--arp-line)", marginTop: 6, overflow: "hidden" }}>
                              <div
                                style={{
                                  width: `${pct}%`,
                                  height: "100%",
                                  background:
                                    c.status === "MET"
                                      ? "var(--arp-green)"
                                      : c.status === "MISSED"
                                        ? "var(--arp-red)"
                                        : "var(--arp-teal)",
                                }}
                              />
                            </div>
                            <div className="sos-sub" style={{ fontSize: 12, marginTop: 4 }}>
                              Owner: {c.company_owner} · Due: {c.due_date} · KPI: {c.linked_kpi_code ?? "Qualitative"}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 28 }}>
                      <KPILineChart
                        title="Carbon Intensity Trajectory"
                        unit="tCO2e/$M"
                        points={activeEng.kpi_series["carbon_intensity_tco2e_per_musd"] ?? []}
                        strokeVar="var(--arp-teal)"
                      />
                      <KPILineChart
                        title="Transition Plan Score"
                        unit="/ 100"
                        points={activeEng.kpi_series["transition_plan_score"] ?? []}
                        targetValue={
                          activeEng.commitments.find((c) => c.linked_kpi_code === "transition_plan_score")
                            ?.target_value ?? 60
                        }
                        strokeVar="var(--arp-green)"
                      />
                    </div>
                  </div>

                  {/* Gap-Driven Briefing & Derived Outreach */}
                  {gapBriefing && (
                    <div className="sos-section">
                      <h3 className="sos-section-title">
                        <span className="sos-text-amber">Gap-driven briefing & derived outreach — {gapBriefing.ticker}</span>
                        <div style={{ display: "flex", gap: 8 }}>
                          <button
                            className="sos-btn-ghost"
                            onClick={() =>
                              generateGapBriefing.mutate({
                                issuerId: activeEng.issuer_id,
                                stageBriefing: true,
                                stageOutreach: false,
                              })
                            }
                          >
                            Stage Briefing
                          </button>
                          <button
                            className="sos-btn-primary"
                            onClick={() =>
                              generateGapBriefing.mutate({
                                issuerId: activeEng.issuer_id,
                                stageBriefing: false,
                                stageOutreach: true,
                              })
                            }
                          >
                            Stage Derived Outreach
                          </button>
                        </div>
                      </h3>
                      <div style={{ display: "grid", gap: 6, marginBottom: 14 }}>
                        {gapBriefing.performance_gaps.map((g) => (
                          <div key={g.area} style={{ fontSize: 13 }}>
                            <b>{g.area}:</b> {g.current} vs {g.benchmark_or_target} —{" "}
                            <span className="sos-sub">{g.follow_up}</span>
                          </div>
                        ))}
                      </div>
                      <div className="sos-paper-quote" style={{ whiteSpace: "pre-wrap" }}>
                        <div className="sos-paper-meta">{gapBriefing.derived_outreach.subject}</div>
                        {gapBriefing.derived_outreach.body}
                      </div>
                    </div>
                  )}

                  {/* Historical & Current Voting Record */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">
                      Historical & upcoming voting record ({activeEng.historical_votes.length} items)
                    </h3>
                    <div className="sos-table-wrap">
                      <table className="sos-table">
                        <thead>
                          <tr>
                            <th>FY</th>
                            <th>Ballot Item</th>
                            <th>Mgmt</th>
                            <th>House Rec</th>
                            <th>Rules</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeEng.historical_votes.map((v, idx) => (
                            <tr key={`${v.fiscal_year}-${v.ballot_number}-${idx}`}>
                              <td style={{ fontFamily: "var(--font-mono)" }}>FY{v.fiscal_year}</td>
                              <td>#{v.ballot_number} {v.title}</td>
                              <td style={{ fontFamily: "var(--font-mono)" }}>{v.management_rec}</td>
                              <td>
                                <span className="sos-status">
                                  <span className={`sos-dot ${v.final_direction === "AGAINST" ? "sos-dot-red" : "sos-dot-green"}`} />
                                  {v.final_direction}
                                </span>
                              </td>
                              <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, color: "var(--arp-amber)" }}>
                                {v.triggered_rules.join(", ") || "—"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Post-Call Documentation Co-Pilot & Interaction Timeline */}
                  <div className="sos-section">
                    <h3 className="sos-section-title">Post-call documentation & interaction timeline</h3>
                    <div style={{ display: "grid", gap: 8, marginBottom: 14 }}>
                      <input
                        className="sos-input"
                        value={counterparties}
                        onChange={(e) => setCounterparties(e.target.value)}
                        placeholder="Counterparties"
                      />
                      <textarea
                        className="sos-textarea"
                        rows={3}
                        value={callNotes}
                        onChange={(e) => setCallNotes(e.target.value)}
                      />
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                        <button
                          className="sos-btn-ghost"
                          onClick={() => stageDocExtraction.mutate(activeEng.engagement_id)}
                        >
                          Stage Extraction
                        </button>
                        <button
                          className="sos-btn-primary"
                          onClick={() => commitInteraction.mutate(activeEng.engagement_id)}
                        >
                          Commit Log + Extract
                        </button>
                      </div>
                    </div>
                    {activeEng.interactions.map((ix) => (
                      <div key={ix.id} style={{ padding: "8px 0 8px 12px", borderLeft: "2px solid var(--arp-teal)", marginBottom: 10 }}>
                        <div className="sos-label">
                          {ix.interaction_date} · {ix.interaction_type} ({ix.counterparties})
                        </div>
                        <div style={{ fontSize: 13.5, marginTop: 2 }}>{ix.summary}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* 3. CLOSED / COMPLETED OBJECTIVES */}
          <div className="sos-section">
            <h3 className="sos-section-title">Closed / completed objectives ({closedEngs.length})</h3>
            <div className="sos-table-wrap">
              <table className="sos-table">
                <thead>
                  <tr>
                    <th>Issuer</th>
                    <th>Thematic Program</th>
                    <th>Objective</th>
                    <th>Outcome</th>
                    <th>Last Activity</th>
                  </tr>
                </thead>
                <tbody>
                  {closedEngs.map((ce) => (
                    <tr key={ce.engagement_id}>
                      <td style={{ fontWeight: 500 }}>
                        <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                          {ce.ticker}
                        </span>{" "}
                        {ce.issuer_name}
                      </td>
                      <td style={{ color: "var(--arp-ink2)" }}>{ce.thematic_program}</td>
                      <td>{ce.objective}</td>
                      <td>
                        <span className="sos-status sos-text-green">
                          <span className="sos-dot sos-dot-green" />
                          {ce.stage}
                        </span>
                      </td>
                      <td style={{ fontFamily: "var(--font-mono)" }}>{ce.last_activity_date}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
