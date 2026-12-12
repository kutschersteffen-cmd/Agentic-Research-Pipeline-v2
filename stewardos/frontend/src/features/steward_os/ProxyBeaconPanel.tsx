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
type BallotFilter = "ALL" | "SIGNIFICANT" | "SPLIT" | "FOR" | "AGAINST" | "REFER" | "NEEDS_YOU";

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
  const [ballotSearch, setBallotSearch] = useState<string>("");
  const [ballotFilter, setBallotFilter] = useState<BallotFilter>("ALL");
  const [extractSummary, setExtractSummary] = useState<string | null>(null);
  const [overrideTargetRecId, setOverrideTargetRecId] = useState<string | null>(null);
  const [overrideDirection, setOverrideDirection] = useState<"FOR" | "AGAINST" | "ABSTAIN" | "REFER">("AGAINST");
  const [overrideRationale, setOverrideRationale] = useState<string>("");
  const [overrideError, setOverrideError] = useState<string | null>(null);
  const qc = useQueryClient();

  const fyMeetings = meetings.filter((m) => m.fiscal_year === fyFilter);

  // Portfolio-wide ProxyBeacon KPIs for active fiscal year
  const allFyResolutions = fyMeetings.flatMap((m) => m.resolutions);
  const totalResCount = allFyResolutions.length;
  const sigCount = allFyResolutions.filter((r) => r.split_voting?.is_significant_srd2).length;
  const splitCount = allFyResolutions.filter((r) => r.split_voting?.is_split).length;
  const referCount = allFyResolutions.filter((r) => r.recommendation?.final_direction === "REFER").length;
  const needsYouCount = allFyResolutions.filter(
    (r) =>
      r.recommendation &&
      (r.recommendation.final_direction === "REFER" ||
        (r.recommendation.final_direction !== r.management_rec &&
          r.recommendation.status !== "APPROVED_RECOMMENDATION"))
  ).length;
  const shadowMatches = allFyResolutions.filter(
    (r) => r.recommendation && r.recommendation.policy_direction === r.recommendation.final_direction
  ).length;
  const shadowPct = totalResCount > 0 ? Math.round((shadowMatches / totalResCount) * 100) : 100;

  const matchesResFilter = (r: ProxyMeetingItem["resolutions"][number]) => {
    const dir = r.recommendation?.final_direction ?? "FOR";
    if (ballotFilter === "SIGNIFICANT") return Boolean(r.split_voting?.is_significant_srd2);
    if (ballotFilter === "SPLIT") return Boolean(r.split_voting?.is_split);
    if (ballotFilter === "FOR") return dir === "FOR";
    if (ballotFilter === "AGAINST") return dir === "AGAINST";
    if (ballotFilter === "REFER") return dir === "REFER";
    if (ballotFilter === "NEEDS_YOU")
      return Boolean(
        r.recommendation &&
          (dir === "REFER" ||
            (dir !== r.management_rec && r.recommendation.status !== "APPROVED_RECOMMENDATION"))
      );
    return true;
  };

  const q = ballotSearch.trim().toLowerCase();
  const filteredMeetings = fyMeetings.filter((m) => {
    const hasResMatch = m.resolutions.some(matchesResFilter);
    if (!hasResMatch) return false;
    if (!q) return true;
    return (
      m.ticker.toLowerCase().includes(q) ||
      m.issuer_name.toLowerCase().includes(q) ||
      m.resolutions.some(
        (r) =>
          r.title.toLowerCase().includes(q) ||
          r.category.toLowerCase().includes(q) ||
          r.ballot_number.toLowerCase().includes(q)
      )
    );
  });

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
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["proxy-meetings"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
  });

  const overrideRec = useMutation({
    mutationFn: (p: { recId: string; direction: string; rationale: string; chunkIds: string[] }) =>
      apiRequest(
        `/v1/kinetic/recommendations/${p.recId}/override`,
        {
          method: "POST",
          body: JSON.stringify({
            proposed_direction: p.direction,
            rationale: p.rationale,
            cited_chunk_ids: p.chunkIds,
          }),
        },
        actor
      ),
    onSuccess: () => {
      setOverrideTargetRecId(null);
      setOverrideRationale("");
      setOverrideError(null);
      qc.invalidateQueries({ queryKey: ["proxy-meetings"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
    onError: (err: unknown) => {
      setOverrideError(err instanceof Error ? err.message : "Override failed (requires >= 50 char rationale & >= 48h before deadline).");
    },
  });

  const mandateOverride = useMutation({
    mutationFn: (p: { resolutionId: string; mandateId: string; direction: string }) =>
      apiRequest(
        `/v1/proxy/resolutions/${p.resolutionId}/mandate-override`,
        {
          method: "POST",
          body: JSON.stringify({ mandate_id: p.mandateId, direction: p.direction }),
        },
        actor
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["proxy-meetings"] });
      qc.invalidateQueries({ queryKey: ["shadow-audit"] });
    },
  });

  const downloadCsv = async (fmt: "csv" | "split_csv", filename: string) => {
    const res = await fetch(`http://127.0.0.1:8010/v1/proxy/exports/${fmt}?fiscal_year=${fyFilter}`);
    const text = await res.text();
    const blob = new Blob([text], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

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
    <div>
      {/* ProxyBeacon Ballots KPI Bar + Quick Exports */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, flexWrap: "wrap", padding: "12px 0", borderBottom: "1px solid var(--arp-line)" }}>
        <div className="sos-kpi-strip" style={{ borderBottom: "none", padding: 0, margin: 0 }}>
          <div className="sos-kpi-item">
            <span className="sos-kpi-value">{shadowPct}%</span>
            <span className="sos-kpi-label">shadow agreement ({shadowMatches}/{totalResCount})</span>
          </div>
          <div className="sos-kpi-item">
            <span className="sos-kpi-value">{sigCount}</span>
            <span className="sos-kpi-label">significant votes (SRD II)</span>
          </div>
          <div className="sos-kpi-item">
            <span className="sos-kpi-value sos-text-amber">{needsYouCount}</span>
            <span className="sos-kpi-label">needs you (HITL queue)</span>
          </div>
          <div className="sos-kpi-item">
            <span className="sos-kpi-value">{splitCount}</span>
            <span className="sos-kpi-label">split across mandates</span>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="sos-btn-primary" onClick={() => downloadCsv("csv", `proxybeacon_decisions_fy${fyFilter}.csv`)}>
            Export Decisions (CSV)
          </button>
          <button className="sos-btn" onClick={() => downloadCsv("split_csv", `proxybeacon_split_decisions_fy${fyFilter}.csv`)}>
            Split Decisions (CSV)
          </button>
        </div>
      </div>

      {/* Filter & Keyboard Triage Bar */}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", padding: "10px 0 14px", borderBottom: "1px solid var(--arp-line)" }}>
        <input
          className="sos-input"
          style={{ width: 240, minHeight: 30 }}
          placeholder="Search ticker, issuer, item, category..."
          value={ballotSearch}
          onChange={(e) => setBallotSearch(e.target.value)}
        />
        {(
          [
            ["ALL", `All (${totalResCount})`],
            ["SIGNIFICANT", `Significant (${sigCount})`],
            ["SPLIT", `Split (${splitCount})`],
            ["FOR", "FOR"],
            ["AGAINST", "AGAINST"],
            ["REFER", `REFER (${referCount})`],
            ["NEEDS_YOU", `Needs you (${needsYouCount})`],
          ] as [BallotFilter, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            className={ballotFilter === key ? "sos-btn-primary" : "sos-btn"}
            style={{ minHeight: 28, padding: "2px 10px", fontSize: 12 }}
            onClick={() => setBallotFilter(key)}
          >
            {label}
          </button>
        ))}
        <span className="sos-label" style={{ marginLeft: "auto", fontFamily: "var(--font-mono)" }}>
          j / k triage
        </span>
      </div>

    <div className="sos-split" style={{ marginTop: 12 }}>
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
            {activeMeeting.resolutions.filter(matchesResFilter).map((r) => {
              const facts = (activeMeeting.governance_facts ?? []).filter(
                (f) => f.resolution_id === r.resolution_id || f.resolution_id === null
              );
              const triggeredSet = new Set(r.recommendation?.triggered_rule_ids ?? []);
              const isOverriding = overrideTargetRecId === r.recommendation?.recommendation_id;
              return (
                <div
                  key={r.resolution_id}
                  style={{ padding: "18px 0", borderBottom: "1px solid var(--arp-line)" }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 15, display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                          #{r.ballot_number}
                        </span>
                        <span>{r.title}</span>
                        {r.split_voting?.is_significant_srd2 && (
                          <span className="sos-text-amber" style={{ fontFamily: "var(--font-mono)", fontSize: 11, border: "1px solid var(--arp-amber)", padding: "0 5px" }}>
                            SIG
                          </span>
                        )}
                        {r.split_voting?.is_split && (
                          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--arp-teal)", border: "1px solid var(--arp-teal)", padding: "0 5px" }}>
                            SPLIT
                          </span>
                        )}
                      </div>
                      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginTop: 6, fontSize: 12.5 }}>
                        <span className="sos-label">{r.proponent}</span>
                        <span className="sos-sub">Mgmt: <b>{r.management_rec}</b></span>
                        <span className="sos-status">
                          <span
                            className={`sos-dot ${
                              r.recommendation?.final_direction === "AGAINST"
                                ? "sos-dot-red"
                                : r.recommendation?.final_direction === "REFER"
                                ? "sos-dot-amber"
                                : "sos-dot-green"
                            }`}
                          />
                          House Rec: <b>{r.recommendation?.final_direction}</b>
                        </span>
                        <span className="sos-label">{r.recommendation?.status}</span>
                      </div>
                    </div>
                    {r.recommendation && (
                      <div style={{ display: "flex", gap: 8 }}>
                        {r.recommendation.status !== "APPROVED_RECOMMENDATION" && (
                          <button
                            className="sos-btn-primary"
                            onClick={() => approveRec.mutate(r.recommendation!.recommendation_id)}
                          >
                            Ratify {r.recommendation.final_direction}
                          </button>
                        )}
                        <button
                          className="sos-btn"
                          onClick={() => {
                            if (isOverriding) {
                              setOverrideTargetRecId(null);
                              setOverrideError(null);
                            } else {
                              setOverrideTargetRecId(r.recommendation!.recommendation_id);
                              setOverrideDirection(
                                r.recommendation!.final_direction === "FOR" ? "AGAINST" : "FOR"
                              );
                              setOverrideError(null);
                            }
                          }}
                        >
                          {isOverriding ? "Cancel" : "Override vote…"}
                        </button>
                      </div>
                    )}
                  </div>

                  {isOverriding && r.recommendation && (
                    <div style={{ marginTop: 10, padding: "10px 12px", borderLeft: "2px solid var(--arp-amber)", background: "rgba(255,255,255,0.02)" }}>
                      <div className="sos-label" style={{ marginBottom: 6 }}>
                        Stewardship Override (Recommendation-Only · Requires ≥50 char rationale & cited DEF 14A evidence)
                      </div>
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                        <select
                          className="sos-select"
                          style={{ width: 130 }}
                          value={overrideDirection}
                          onChange={(e) => setOverrideDirection(e.target.value as "FOR" | "AGAINST" | "ABSTAIN" | "REFER")}
                        >
                          <option value="FOR">FOR</option>
                          <option value="AGAINST">AGAINST</option>
                          <option value="ABSTAIN">ABSTAIN</option>
                          <option value="REFER">REFER</option>
                        </select>
                        <input
                          className="sos-input"
                          style={{ flex: 1, minWidth: 260 }}
                          placeholder="Enter documented stewardship rationale (min 50 chars)..."
                          value={overrideRationale}
                          onChange={(e) => setOverrideRationale(e.target.value)}
                        />
                        <button
                          className="sos-btn-primary"
                          disabled={overrideRec.isPending}
                          onClick={() =>
                            overrideRec.mutate({
                              recId: r.recommendation!.recommendation_id,
                              direction: overrideDirection,
                              rationale: overrideRationale,
                              chunkIds:
                                (r.recommendation!.cited_chunk_ids?.length ?? 0) > 0
                                  ? r.recommendation!.cited_chunk_ids ?? []
                                  : facts.map((f) => f.source_chunk_id).filter(Boolean) as string[],
                            })
                          }
                        >
                          Submit Override
                        </button>
                      </div>
                      {overrideError && <div className="sos-text-amber" style={{ fontSize: 12, marginTop: 6 }}>{overrideError}</div>}
                    </div>
                  )}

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
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 8, marginTop: 6 }}>
                        {r.split_voting.mandate_allocations.map((a) => (
                          <div
                            key={a.mandate_id}
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              gap: 8,
                              padding: "6px 0",
                              borderBottom: "1px solid var(--arp-line)",
                              fontSize: 12,
                            }}
                          >
                            <div>
                              <div style={{ fontWeight: 500 }}>
                                {a.mandate_name} <span className="sos-sub">({a.aum_share_pct}%)</span>
                              </div>
                              <div className="sos-sub" style={{ fontSize: 11 }}>{a.policy_name}</div>
                            </div>
                            <select
                              className="sos-select"
                              style={{ width: 92, minHeight: 26, padding: "2px 6px", fontSize: 11.5 }}
                              value={a.direction}
                              onChange={(e) =>
                                mandateOverride.mutate({
                                  resolutionId: r.resolution_id,
                                  mandateId: a.mandate_id,
                                  direction: e.target.value,
                                })
                              }
                            >
                              <option value="FOR">FOR</option>
                              <option value="AGAINST">AGAINST</option>
                              <option value="ABSTAIN">ABSTAIN</option>
                              <option value="REFER">REFER</option>
                            </select>
                          </div>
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
    </div>
      )}
    </div>
  );
}
