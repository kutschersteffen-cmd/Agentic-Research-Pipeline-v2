import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ActorKey,
  apiRequest,
  PeerBenchmarkResponse,
  ProxyMeetingItem,
} from "../../api/typedClient";
import {
  PolicyAndBacktestTab,
  RealSecLabTab,
  ShadowAndAuditTab,
} from "./ProxyBeaconSubTabs";

type ProxySubTab = "ballots" | "sec_lab" | "policy_backtest" | "shadow_audit";

interface Props {
  actor: ActorKey;
  meetings: ProxyMeetingItem[];
  onPackStaged: () => void;
  onOpenWhatIf: () => void;
  onOpenEvidence: (chunkId: string, label?: string, quote?: string) => void;
}

export function ProxyBeaconPanel({ actor, meetings, onPackStaged, onOpenWhatIf, onOpenEvidence }: Props) {
  const [subTab, setSubTab] = useState<ProxySubTab>("ballots");
  const [selectedMeetingId, setSelectedMeetingId] = useState<string | null>(null);
  const [fyFilter, setFyFilter] = useState<number>(2026);
  const [extractSummary, setExtractSummary] = useState<string | null>(null);
  const qc = useQueryClient();

  const filteredMeetings = meetings.filter((m) => m.fiscal_year === fyFilter);
  const activeMeeting =
    filteredMeetings.find((m) => m.meeting_id === selectedMeetingId) ?? filteredMeetings[0] ?? null;

  // j/k keyboard triage across proxy meetings
  useEffect(() => {
    if (subTab !== "ballots" || filteredMeetings.length === 0) return;
    const onKey = (e: KeyboardEvent) => {
      if (["INPUT", "TEXTAREA", "SELECT"].includes((e.target as HTMLElement)?.tagName)) return;
      const idx = filteredMeetings.findIndex((m) => m.meeting_id === activeMeeting?.meeting_id);
      if (e.key === "j" && idx < filteredMeetings.length - 1) {
        setSelectedMeetingId(filteredMeetings[idx + 1].meeting_id);
      } else if (e.key === "k" && idx > 0) {
        setSelectedMeetingId(filteredMeetings[idx - 1].meeting_id);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [subTab, filteredMeetings, activeMeeting]);

  const peerQ = useQuery({
    queryKey: ["peer-benchmark", activeMeeting?.issuer_id],
    enabled: Boolean(activeMeeting?.issuer_id),
    queryFn: () =>
      apiRequest<PeerBenchmarkResponse>(
        `/v1/proxy/issuers/${activeMeeting!.issuer_id}/peer-benchmark`,
        {},
        actor
      ),
  });

  const approveRec = useMutation({
    mutationFn: (recId: string) =>
      apiRequest(`/v1/kinetic/recommendations/${recId}/approve`, { method: "POST" }, actor),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["proxy-meetings"] }),
  });

  const stagePack = useMutation({
    mutationFn: (meetingId: string) =>
      apiRequest(`/v1/proxy/meetings/${meetingId}/research-pack?stage=true`, { method: "POST" }, actor),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["staged-actions"] });
      onPackStaged();
    },
  });

  const extractFacts = useMutation({
    mutationFn: (meetingId: string) =>
      apiRequest<{ chunks_scanned: number; extracted_facts: unknown[] }>(
        `/v1/proxy/meetings/${meetingId}/extract-facts`,
        { method: "POST" },
        actor
      ),
    onSuccess: (data) => {
      setExtractSummary(
        `Scanned ${data.chunks_scanned} public DEF 14A/10-K chunks; extracted ${data.extracted_facts.length} governance facts with verbatim source links.`
      );
    },
  });

  return (
    <div>
      <div className="sos-tab-strip">
        <button className={`sos-tab ${subTab === "ballots" ? "active" : ""}`} onClick={() => setSubTab("ballots")}>
          Ballots & Grounding
        </button>
        <button className={`sos-tab ${subTab === "sec_lab" ? "active" : ""}`} onClick={() => setSubTab("sec_lab")}>
          Real SEC Lab
        </button>
        <button className={`sos-tab ${subTab === "policy_backtest" ? "active" : ""}`} onClick={() => setSubTab("policy_backtest")}>
          Policy & Backtest (46 Rules)
        </button>
        <button className={`sos-tab ${subTab === "shadow_audit" ? "active" : ""}`} onClick={() => setSubTab("shadow_audit")}>
          Shadow & SHA-256 Audit
        </button>
      </div>

      {subTab === "sec_lab" && <RealSecLabTab actor={actor} />}
      {subTab === "policy_backtest" && <PolicyAndBacktestTab actor={actor} />}
      {subTab === "shadow_audit" && <ShadowAndAuditTab actor={actor} />}

      {subTab === "ballots" && (
    <div className="sos-split">
      <div className="sos-master">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <span className="sos-label">Proxy statements ({filteredMeetings.length})</span>
          <select
            className="sos-select"
            style={{ width: "auto", minHeight: 28, padding: "2px 6px" }}
            value={fyFilter}
            onChange={(e) => {
              setFyFilter(Number(e.target.value));
              setSelectedMeetingId(null);
            }}
          >
            <option value={2026}>FY2026</option>
            <option value={2025}>FY2025</option>
          </select>
        </div>
        <div className="sos-list">
          {filteredMeetings.map((m) => {
            const conflicts = m.resolutions.filter(
              (r) => r.recommendation && r.recommendation.final_direction !== r.management_rec
            ).length;
            return (
              <button
                key={m.meeting_id}
                className={`sos-list-row ${activeMeeting?.meeting_id === m.meeting_id ? "selected" : ""}`}
                onClick={() => {
                  setSelectedMeetingId(m.meeting_id);
                  setExtractSummary(null);
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <span style={{ fontWeight: 500 }}>
                    <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                      {m.ticker}
                    </span>{" "}
                    {m.issuer_name}
                  </span>
                  {conflicts > 0 && (
                    <span className="sos-status sos-text-amber">
                      <span className="sos-dot sos-dot-amber" />
                      {conflicts}
                    </span>
                  )}
                </div>
                <div className="sos-sub" style={{ fontSize: 12 }}>
                  FY{m.fiscal_year} AGM · {m.meeting_date}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {activeMeeting && (
        <div className="sos-detail">
          {/* 1. Current Proxy Statement Header */}
          <div className="sos-section">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
              <div>
                <h2 style={{ margin: 0, fontSize: 22, fontWeight: 600 }}>
                  <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                    {activeMeeting.ticker}
                  </span>{" "}
                  {activeMeeting.issuer_name}
                </h2>
                <div className="sos-sub" style={{ marginTop: 4 }}>
                  FY{activeMeeting.fiscal_year} AGM ({activeMeeting.meeting_date})
                  {activeMeeting.source_filing && (
                    <>
                      {" "}·{" "}
                      <a
                        href={activeMeeting.source_filing.source_url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: "var(--arp-teal)", fontFamily: "var(--font-mono)" }}
                      >
                        SEC {activeMeeting.source_filing.form_type} ({activeMeeting.source_filing.accession_number})
                      </a>{" "}
                      filed {activeMeeting.source_filing.filing_date}
                    </>
                  )}
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button className="sos-btn-ghost" onClick={onOpenWhatIf}>
                  What-If Simulator
                </button>
                <button
                  className="sos-btn-ghost"
                  onClick={() => extractFacts.mutate(activeMeeting.meeting_id)}
                >
                  Re-Extract Facts
                </button>
                <button
                  className="sos-btn-primary"
                  onClick={() => stagePack.mutate(activeMeeting.meeting_id)}
                >
                  Stage AGM Pack
                </button>
              </div>
            </div>
            {extractSummary && (
              <div className="sos-sub sos-text-teal" style={{ marginTop: 10 }}>
                {extractSummary}
              </div>
            )}
          </div>

          {/* 2. Peer-Group Benchmark */}
          {peerQ.data && (
            <div className="sos-section">
              <h3 className="sos-section-title">
                <span>{peerQ.data.peer_group}</span>
                <span className="sos-label">{peerQ.data.peer_tickers.join(", ") || "Universe"}</span>
              </h3>
              <div className="sos-table-wrap">
                <table className="sos-table">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th className="sos-num">{peerQ.data.ticker}</th>
                      <th className="sos-num">Peer Median</th>
                      <th className="sos-num">Percentile</th>
                      <th>Standing</th>
                    </tr>
                  </thead>
                  <tbody>
                    {peerQ.data.metrics.map((m) => (
                      <tr key={m.kpi_code}>
                        <td>{m.label}</td>
                        <td className="sos-num">
                          <b>{m.issuer_value}</b> {m.unit}
                        </td>
                        <td className="sos-num" style={{ color: "var(--arp-ink3)" }}>
                          {m.peer_median} {m.unit}
                        </td>
                        <td className="sos-num">{m.percentile_rank}%</td>
                        <td>
                          <span className="sos-status">
                            <span className={`sos-dot ${m.status === "LEADING" ? "sos-dot-green" : "sos-dot-amber"}`} />
                            {m.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 3. Ballot Items & 4-Stage Traceability */}
          <div className="sos-section">
            <h3 className="sos-section-title">
              Ballot items, policy rule mapping & verbatim DEF 14A traceability
            </h3>
            {activeMeeting.resolutions.map((r) => {
              const facts = (activeMeeting.governance_facts ?? []).filter(
                (f) => f.resolution_id === r.resolution_id || f.resolution_id === null
              );
              const triggeredSet = new Set(r.recommendation?.triggered_rule_ids ?? []);
              return (
                <div
                  key={r.resolution_id}
                  style={{ padding: "18px 0", borderBottom: "1px solid var(--arp-line)" }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 15 }}>
                        <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                          #{r.ballot_number}
                        </span>{" "}
                        {r.title}
                      </div>
                      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginTop: 6, fontSize: 12.5 }}>
                        <span className="sos-label">{r.proponent}</span>
                        <span className="sos-sub">Mgmt: <b>{r.management_rec}</b></span>
                        <span className="sos-status">
                          <span
                            className={`sos-dot ${
                              r.recommendation?.final_direction === "AGAINST" ? "sos-dot-red" : "sos-dot-green"
                            }`}
                          />
                          House Rec: <b>{r.recommendation?.final_direction}</b>
                        </span>
                        <span className="sos-label">{r.recommendation?.status}</span>
                      </div>
                    </div>
                    {r.recommendation && r.recommendation.status !== "APPROVED_RECOMMENDATION" && (
                      <button
                        className="sos-btn-primary"
                        onClick={() => approveRec.mutate(r.recommendation!.recommendation_id)}
                      >
                        Approve Rec
                      </button>
                    )}
                  </div>

                  {r.mapped_policy_rules && r.mapped_policy_rules.length > 0 && (
                    <div className="sos-table-wrap" style={{ marginTop: 10 }}>
                      <table className="sos-table">
                        <thead>
                          <tr>
                            <th>Mapped Rule</th>
                            <th>Threshold</th>
                            <th>Result</th>
                          </tr>
                        </thead>
                        <tbody>
                          {r.mapped_policy_rules.map((rule) => {
                            const hit = Array.from(triggeredSet).some((t) =>
                              t.startsWith(rule.rule_id.slice(0, 6))
                            );
                            return (
                              <tr key={rule.rule_id}>
                                <td>
                                  <span style={{ fontFamily: "var(--font-mono)" }}>{rule.rule_id}</span> — {rule.rule_name}
                                </td>
                                <td style={{ color: "var(--arp-ink2)" }}>{rule.threshold}</td>
                                <td>
                                  <span className={`sos-status ${hit ? "sos-text-amber" : "sos-text-green"}`}>
                                    <span className={`sos-dot ${hit ? "sos-dot-amber" : "sos-dot-green"}`} />
                                    {hit ? "TRIGGERED" : "PASS"}
                                  </span>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {r.recommendation?.rationale && (
                    <div className="sos-sub" style={{ marginTop: 8 }}>
                      <b>Rule engine:</b> {r.recommendation.rationale}
                    </div>
                  )}

                  {r.split_voting && (
                    <div style={{ marginTop: 10 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 4 }}>
                        <span className="sos-label">
                          Split Voting &amp; Client Mandates
                          {r.split_voting.is_significant_srd2 && (
                            <span className="sos-text-amber"> · SRD II: {r.split_voting.srd2_markers.join(", ")}</span>
                          )}
                        </span>
                        <span style={{ fontFamily: "var(--font-mono)" }}>
                          FOR {r.split_voting.for_pct}% · AGAINST {r.split_voting.against_pct}%
                        </span>
                      </div>
                      <div style={{ display: "flex", height: 4, overflow: "hidden", marginBottom: 6 }}>
                        <div style={{ width: `${r.split_voting.for_pct}%`, background: "var(--arp-green)" }} />
                        <div style={{ width: `${r.split_voting.against_pct}%`, background: "var(--arp-red)" }} />
                      </div>
                      <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 12, color: "var(--arp-ink2)" }}>
                        {r.split_voting.mandate_allocations.map((a) => (
                          <span key={a.mandate_id}>
                            {a.mandate_name} ({a.aum_share_pct}%): <b>{a.direction}</b>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {facts.length > 0 && (
                    <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
                      {facts.map((f) => (
                        <div
                          key={f.id}
                          role="button"
                          tabIndex={0}
                          className="sos-paper-quote sos-paper-quote-clickable"
                          onClick={() => {
                            if (f.source_chunk_id) {
                              onOpenEvidence(f.source_chunk_id, f.fact_label, f.verbatim_quote);
                            }
                          }}
                          onKeyDown={(e) => {
                            if ((e.key === "Enter" || e.key === " ") && f.source_chunk_id) {
                              e.preventDefault();
                              onOpenEvidence(f.source_chunk_id, f.fact_label, f.verbatim_quote);
                            }
                          }}
                        >
                          <div className="sos-paper-meta" style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
                            <span>
                              {f.fact_label}:{" "}
                              <b>
                                {f.value_numeric ??
                                  (f.value_bool !== null ? String(f.value_bool) : f.value_text)}
                              </b>
                            </span>
                            <span style={{ color: "#1c5e63", textDecoration: "underline" }}>
                              Chunk {f.source_chunk_id?.slice(0, 8) ?? "—"} · Open SEC {activeMeeting.source_filing?.form_type ?? "Filing"} &amp; Trace →
                            </span>
                          </div>
                          &ldquo;{f.verbatim_quote}&rdquo;
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
      )}
    </div>
  );
}
