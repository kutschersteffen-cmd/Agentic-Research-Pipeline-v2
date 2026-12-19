import type { CompanyPeerBenchmarkOut, CompanyPeerRowOut } from "./analyticsApi";

const C_NAVY = "#0B1F3A";
const C_PETROL = "#2E9AA6";
const C_GREEN = "#1E6B4B";
const C_RED = "#B8434A";

function PeerTable({
  rows,
  onPick,
  focusName,
}: {
  rows: CompanyPeerRowOut[];
  onPick: (row: CompanyPeerRowOut) => void;
  focusName: string | null;
}) {
  return (
    <table className="pb-rows vs-table">
      <thead>
        <tr>
          <th>Company</th>
          <th>Country</th>
          <th className="vs-num">Against %</th>
          <th className="vs-num">Dissents</th>
          <th className="vs-num">vs. Peer</th>
          <th>Top Guidelines</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr
            key={r.company_name}
            aria-selected={focusName === r.company_name}
            onClick={() => onPick(r)}
            style={{ cursor: "pointer" }}
          >
            <td><strong>{r.company_name}</strong></td>
            <td className="vs-muted">{r.country}</td>
            <td className="vs-num vs-mono" style={{ color: (r.dissent_rate_pct ?? 0) >= 35 ? C_RED : C_GREEN, fontWeight: 600 }}>
              {(r.dissent_rate_pct ?? 0).toFixed(1)}%
            </td>
            <td className="vs-num vs-mono">{r.dissent_count ?? 0}/{r.votable_proposals ?? 0}</td>
            <td className="vs-num vs-mono" style={{ color: (r.vs_peer_pp ?? 0) > 0 ? C_RED : C_GREEN }}>
              {(r.vs_peer_pp ?? 0) > 0 ? "+" : ""}{(r.vs_peer_pp ?? 0).toFixed(1)}pp
            </td>
            <td className="vs-mono vs-muted">{(r.top_clauses ?? []).map((c) => `§${c}`).join(", ") || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function CompanyPeerBenchmark({
  data,
  dateRange = "2023–2026",
  forceTable = false,
  onSelectCompany,
}: {
  data: CompanyPeerBenchmarkOut;
  dateRange?: string;
  forceTable?: boolean;
  onSelectCompany: (row: CompanyPeerRowOut) => void;
}) {
  const worst = data.worst_performers ?? [];
  const best = data.best_performers ?? [];
  const focus = data.focus_company ?? null;

  if (!worst.length && !best.length) {
    return <p className="vs-empty">No companies with at least 5 votable proposals match this sector / region peer group.</p>;
  }

  // Peer spectrum (0% -> max dissent rate)
  const spectrum = [...best, ...worst].filter(
    (item, idx, arr) => arr.findIndex((x) => x.company_name === item.company_name) === idx,
  );
  const maxRate = Math.max(...spectrum.map((r) => r.dissent_rate_pct ?? 0), 60);
  const posPct = (v: number) => Math.min(98, Math.max(2, (v / maxRate) * 100));

  return (
    <div className="vs-grid">
      {/* 1. Peer Spectrum Strip (Best -> Peer Median -> Focus -> Worst) */}
      <article className="vs-card vs-span-2">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>
              Peer Governance Spectrum — {data.peer_group_label}
              <span className="vs-cnt">{dateRange} · {data.peer_count} peers</span>
            </h3>
            <p>
              Governance performance ranked by Votes Against Management (%) — lower dissent = better performance · Peer Avg {(data.peer_avg_dissent_pct ?? 0).toFixed(1)}% · Median {(data.peer_median_dissent_pct ?? 0).toFixed(1)}%
            </p>
          </div>
        </header>
        <div className="vs-card-body" style={{ minHeight: 112 }}>
          <div className="vs-legend" style={{ marginBottom: 10 }}>
            <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_GREEN }} />Best Performers (Lowest Votes Against)</span>
            <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_PETROL }} />Peer Median ({(data.peer_median_dissent_pct ?? 0).toFixed(1)}%)</span>
            <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_NAVY }} />Focus Company{focus ? ` (${focus.company_name}: ${(focus.dissent_rate_pct ?? 0).toFixed(1)}%)` : ""}</span>
            <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_RED }} />Worst Performers (Highest Votes Against)</span>
          </div>
          <div style={{ position: "relative", height: 54, margin: "8px 12px 0" }}>
            <div style={{ position: "absolute", top: 24, left: 0, right: 0, height: 3, background: "var(--arp-line)", borderRadius: 2 }} />
            {/* Peer Median Marker */}
            <div
              style={{ position: "absolute", top: 8, left: `${posPct(data.peer_median_dissent_pct ?? 0)}%`, width: 2, height: 34, background: C_PETROL }}
              title={`Peer Median: ${(data.peer_median_dissent_pct ?? 0).toFixed(1)}%`}
            />
            {spectrum.map((c) => {
              const isFocus = focus?.company_name === c.company_name;
              const rate = c.dissent_rate_pct ?? 0;
              const col = isFocus ? C_NAVY : rate <= (data.peer_median_dissent_pct ?? 25) ? C_GREEN : C_RED;
              const size = isFocus ? 14 : 9;
              return (
                <button
                  key={c.company_name}
                  type="button"
                  onClick={() => onSelectCompany(c)}
                  title={`${c.company_name} (${c.country}): ${rate.toFixed(1)}% Votes Against (${c.dissent_count}/${c.votable_proposals})`}
                  style={{
                    position: "absolute",
                    top: 25 - size / 2,
                    left: `calc(${posPct(rate)}% - ${size / 2}px)`,
                    width: size,
                    height: size,
                    padding: 0,
                    minHeight: 0,
                    borderRadius: "50%",
                    border: isFocus ? "2px solid #ffffff" : "0",
                    boxShadow: isFocus ? `0 0 0 2px ${C_NAVY}` : "none",
                    background: col,
                    cursor: "pointer",
                  }}
                />
              );
            })}
            <div className="vs-mono vs-muted" style={{ position: "absolute", top: 38, left: 0, fontSize: 11 }}>0% (Best)</div>
            <div className="vs-mono vs-muted" style={{ position: "absolute", top: 38, right: 0, fontSize: 11 }}>{maxRate.toFixed(0)}% (Worst)</div>
          </div>
        </div>
      </article>

      {/* 2. Worst Governance Performers (Highest Votes Against) */}
      <article className="vs-card">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>Worst Performers — Highest Votes Against<span className="vs-cnt">{dateRange} · {worst.length}</span></h3>
            <p>Companies with the highest share of votes against management in {data.peer_group_label}</p>
          </div>
        </header>
        <div className="vs-card-body">
          {forceTable ? (
            <PeerTable rows={worst} onPick={onSelectCompany} focusName={focus?.company_name ?? null} />
          ) : (
            <div className="vs-hbars">
              <div className="vs-hbar-head">
                <span>Company</span>
                <span>Votes Against %</span>
                <span className="vs-num">vs. Peer</span>
              </div>
              {worst.map((r) => {
                const rate = r.dissent_rate_pct ?? 0;
                const spread = r.vs_peer_pp ?? 0;
                return (
                  <div
                    key={r.company_name}
                    className="vs-hbar-multi"
                    style={{ gridTemplateColumns: "minmax(125px, 180px) minmax(0, 1fr) 54px 62px", cursor: "pointer" }}
                    onClick={() => onSelectCompany(r)}
                  >
                    <span className="vs-hbar-lbl" title={`${r.company_name} (${r.country})`}>
                      {r.company_name}
                    </span>
                    <div className="vs-hbar-track">
                      <div className="vs-hbar-fill" style={{ width: `${Math.min(100, (rate / maxRate) * 100).toFixed(1)}%`, background: focus?.company_name === r.company_name ? C_NAVY : C_RED }} />
                    </div>
                    <span className="vs-hbar-val vs-mono" style={{ color: C_RED, fontWeight: 600 }}>{rate.toFixed(1)}%</span>
                    <span className="vs-hbar-val vs-mono vs-muted">{spread > 0 ? "+" : ""}{spread.toFixed(1)}pp</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </article>

      {/* 3. Best Governance Performers (Lowest Votes Against) */}
      <article className="vs-card">
        <header className="vs-card-head">
          <div className="vs-card-title">
            <h3>Best Performers — Lowest Votes Against<span className="vs-cnt">{dateRange} · {best.length}</span></h3>
            <p>Highest-alignment companies with minimal votes against management in {data.peer_group_label}</p>
          </div>
        </header>
        <div className="vs-card-body">
          {forceTable ? (
            <PeerTable rows={best} onPick={onSelectCompany} focusName={focus?.company_name ?? null} />
          ) : (
            <div className="vs-hbars">
              <div className="vs-hbar-head">
                <span>Company</span>
                <span>FOR Support %</span>
                <span className="vs-num">Against %</span>
              </div>
              {best.map((r) => {
                const forRate = r.for_rate_pct ?? 0;
                const disRate = r.dissent_rate_pct ?? 0;
                return (
                  <div
                    key={r.company_name}
                    className="vs-hbar-multi"
                    style={{ gridTemplateColumns: "minmax(125px, 180px) minmax(0, 1fr) 54px 54px", cursor: "pointer" }}
                    onClick={() => onSelectCompany(r)}
                  >
                    <span className="vs-hbar-lbl" title={`${r.company_name} (${r.country})`}>
                      {r.company_name}
                    </span>
                    <div className="vs-hbar-track">
                      <div className="vs-hbar-fill" style={{ width: `${Math.min(100, forRate).toFixed(1)}%`, background: focus?.company_name === r.company_name ? C_NAVY : C_GREEN }} />
                    </div>
                    <span className="vs-hbar-val vs-mono" style={{ color: C_GREEN, fontWeight: 600 }}>{forRate.toFixed(1)}%</span>
                    <span className="vs-hbar-val vs-mono vs-muted">{disRate.toFixed(1)}%</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </article>
    </div>
  );
}
