import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ActorKey, apiRequest } from "../../api/typedClient";

interface PortfolioSimResult {
  fiscal_year_filter: number | null;
  total_resolutions_simulated: number;
  total_flipped: number;
  flipped_for_to_against: number;
  flipped_against_to_for: number;
  baseline_mgmt_support_pct: number;
  simulated_mgmt_support_pct: number;
  flipped_resolutions: Array<{
    resolution_id: string;
    fiscal_year: number;
    meeting_date: string;
    ticker: string;
    issuer_name: string;
    ballot_number: string;
    title: string;
    category: string;
    proponent: string;
    baseline_direction: string;
    simulated_direction: string;
    baseline_rules: string[];
    simulated_rules: string[];
    explanation: string;
  }>;
}

export function PolicyWhatIfPanel({ actor }: { actor: ActorKey }) {
  const [fiscalYear, setFiscalYear] = useState<string>("all");
  const [maxBoards, setMaxBoards] = useState(3);
  const [minIndep, setMinIndep] = useState(75);
  const [maxPayRatio, setMaxPayRatio] = useState(2.0);
  const [minTpScore, setMinTpScore] = useState(60);
  const [maxAuditorYrs, setMaxAuditorYrs] = useState(20);
  const [maxNonAuditPct, setMaxNonAuditPct] = useState(50);

  const simQ = useQuery({
    queryKey: [
      "portfolio-policy-sim",
      fiscalYear,
      maxBoards,
      minIndep,
      maxPayRatio,
      minTpScore,
      maxAuditorYrs,
      maxNonAuditPct,
    ],
    queryFn: () =>
      apiRequest<PortfolioSimResult>(
        "/v1/proxy/simulate-portfolio",
        {
          method: "POST",
          body: JSON.stringify({
            fiscal_year: fiscalYear === "all" ? null : Number(fiscalYear),
            max_director_boards: maxBoards,
            min_board_independence_pct: minIndep,
            max_ceo_pay_ratio: maxPayRatio,
            min_transition_plan_score: minTpScore,
            max_auditor_tenure_years: maxAuditorYrs,
            max_non_audit_fee_pct: maxNonAuditPct,
          }),
        },
        actor
      ),
  });

  const data = simQ.data;

  return (
    <div>
      <div className="sos-section">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12, marginBottom: 16 }}>
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <label className="sos-label" htmlFor="sim-fy">Agenda scope</label>
            <select
              id="sim-fy"
              className="sos-select"
              style={{ width: "auto" }}
              value={fiscalYear}
              onChange={(e) => setFiscalYear(e.target.value)}
            >
              <option value="all">All agendas (FY2025 + FY2026)</option>
              <option value="2025">FY2025 historical</option>
              <option value="2026">FY2026 upcoming</option>
            </select>
          </div>
          <button
            className="sos-btn-ghost"
            onClick={() => {
              setMaxBoards(4);
              setMinIndep(50);
              setMaxPayRatio(2.5);
              setMinTpScore(50);
              setMaxAuditorYrs(20);
              setMaxNonAuditPct(50);
            }}
          >
            Reset to house defaults
          </button>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
            gap: 16,
            fontSize: 13,
          }}
        >
          <label>
            Max public boards: <b style={{ fontFamily: "var(--font-mono)" }}>{maxBoards}</b>{" "}
            <span className="sos-label">(default 4)</span>
            <input type="range" min={1} max={6} value={maxBoards} onChange={(e) => setMaxBoards(Number(e.target.value))} style={{ width: "100%" }} />
          </label>
          <label>
            Min independence: <b style={{ fontFamily: "var(--font-mono)" }}>{minIndep}%</b>{" "}
            <span className="sos-label">(50%)</span>
            <input type="range" min={30} max={95} step={5} value={minIndep} onChange={(e) => setMinIndep(Number(e.target.value))} style={{ width: "100%" }} />
          </label>
          <label>
            Max CEO pay: <b style={{ fontFamily: "var(--font-mono)" }}>{maxPayRatio}x</b>{" "}
            <span className="sos-label">(2.5x)</span>
            <input type="range" min={1.0} max={4.0} step={0.1} value={maxPayRatio} onChange={(e) => setMaxPayRatio(Number(e.target.value))} style={{ width: "100%" }} />
          </label>
          <label>
            Min transition: <b style={{ fontFamily: "var(--font-mono)" }}>{minTpScore}</b>{" "}
            <span className="sos-label">(50/100)</span>
            <input type="range" min={20} max={85} step={5} value={minTpScore} onChange={(e) => setMinTpScore(Number(e.target.value))} style={{ width: "100%" }} />
          </label>
          <label>
            Max auditor tenure: <b style={{ fontFamily: "var(--font-mono)" }}>{maxAuditorYrs}y</b>{" "}
            <span className="sos-label">(20y)</span>
            <input type="range" min={5} max={50} step={5} value={maxAuditorYrs} onChange={(e) => setMaxAuditorYrs(Number(e.target.value))} style={{ width: "100%" }} />
          </label>
          <label>
            Max non-audit fees: <b style={{ fontFamily: "var(--font-mono)" }}>{maxNonAuditPct}%</b>{" "}
            <span className="sos-label">(50%)</span>
            <input type="range" min={10} max={70} step={5} value={maxNonAuditPct} onChange={(e) => setMaxNonAuditPct(Number(e.target.value))} style={{ width: "100%" }} />
          </label>
        </div>
      </div>

      {data && (
        <>
          <div className="sos-stat-strip">
            <span className="sos-stat">
              <b>{data.total_resolutions_simulated}</b> resolutions simulated
            </span>
            <span className={`sos-stat ${data.total_flipped > 0 ? "sos-stat-amber" : ""}`}>
              <b>{data.total_flipped}</b> vote decisions flipped ({data.flipped_for_to_against} FOR→AGAINST,{" "}
              {data.flipped_against_to_for} AGAINST→FOR)
            </span>
            <span className="sos-stat">
              <b>{data.baseline_mgmt_support_pct}% → {data.simulated_mgmt_support_pct}%</b> mgmt support
            </span>
          </div>

          <div className="sos-section">
            <h3 className="sos-section-title">Flipped vote decisions ({data.flipped_resolutions.length})</h3>
            {data.flipped_resolutions.length === 0 ? (
              <div className="sos-sub">
                No vote decisions changed under these thresholds. Adjust sliders above to inspect sensitivity.
              </div>
            ) : (
              <div className="sos-table-wrap">
                <table className="sos-table">
                  <thead>
                    <tr>
                      <th>FY</th>
                      <th>Issuer</th>
                      <th>Ballot Item</th>
                      <th>Baseline</th>
                      <th>Simulated</th>
                      <th>Rule Change Trace</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.flipped_resolutions.map((f) => (
                      <tr key={f.resolution_id}>
                        <td style={{ fontFamily: "var(--font-mono)" }}>FY{f.fiscal_year}</td>
                        <td style={{ fontWeight: 500 }}>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                            {f.ticker}
                          </span>{" "}
                          {f.issuer_name}
                        </td>
                        <td>
                          <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-ink3)" }}>
                            #{f.ballot_number}
                          </span>{" "}
                          {f.title}
                        </td>
                        <td>
                          <span className="sos-status">
                            <span className={`sos-dot ${f.baseline_direction === "AGAINST" ? "sos-dot-red" : "sos-dot-green"}`} />
                            {f.baseline_direction}
                          </span>
                        </td>
                        <td>
                          <span className="sos-status">
                            <span className={`sos-dot ${f.simulated_direction === "AGAINST" ? "sos-dot-red" : "sos-dot-green"}`} />
                            <b>{f.simulated_direction}</b>
                          </span>
                        </td>
                        <td style={{ fontSize: 12.5, color: "var(--arp-ink2)" }}>
                          <div style={{ fontFamily: "var(--font-mono)", color: "var(--arp-amber)" }}>
                            {f.simulated_rules.join(", ") || "Rules cleared"}
                          </div>
                          <div>{f.explanation}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
