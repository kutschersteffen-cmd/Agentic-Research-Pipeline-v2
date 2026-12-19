import type { SplitVoteItemOut, SplitVotesOut } from "./analyticsApi";

const C_GREEN = "#1E6B4B";
const C_RED = "#B8434A";
const C_VIOLET = "#6D4C9E";

export function SplitVoteDetector({
  data,
  loading,
  dateRange = "2023–2026",
  selectedKey,
  onSelectSplit,
}: {
  data?: SplitVotesOut;
  loading: boolean;
  dateRange?: string;
  selectedKey: string | null;
  onSelectSplit: (item: SplitVoteItemOut) => void;
}) {
  const items: SplitVoteItemOut[] = data?.items ?? [];
  const alignPct = data?.alignment_pct ?? 100;

  return (
    <article className="vs-card vs-span-2">
      <header className="vs-card-head">
        <div className="vs-card-title">
          <h3>
            Cross-Entity Split-Vote Detector
            <span className="vs-cnt">{dateRange}{data ? ` · ${data.split_count} split resolutions` : ""}</span>
          </h3>
          <p>
            Resolutions where DWS legal entities cast different votes on the same ballot item · click a row to inspect entity breakdown
          </p>
        </div>
        {data && (
          <div className="vs-card-actions" style={{ gap: 14 }}>
            <span className="vs-mono" style={{ fontSize: 12, color: alignPct >= 98 ? C_GREEN : C_VIOLET, fontWeight: 700 }}>
              Cross-Entity Alignment: {alignPct.toFixed(1)}% ({data.total_resolutions_checked.toLocaleString("en-US")} checked)
            </span>
          </div>
        )}
      </header>
      <div className="vs-card-body" style={{ minHeight: 150 }}>
        {loading && <p className="vs-muted">Checking cross-entity ballot alignment across DWS legal entities…</p>}
        {!loading && items.length === 0 && (
          <p className="vs-muted">
            100% cross-entity voting alignment under the active filter scope — no split-vote resolutions detected.
          </p>
        )}
        {!loading && items.length > 0 && (
          <div style={{ maxHeight: 300, overflowY: "auto", overflowX: "auto" }}>
            <table className="pb-rows vs-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Company</th>
                  <th>Item &amp; Proposal</th>
                  <th>Entity Vote Split</th>
                  <th>Guideline</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item, idx) => {
                  const key = `${item.company_name}-${item.meeting_date}-${item.item_number}`;
                  const entries = Object.entries(item.votes_by_entity ?? {});
                  return (
                    <tr
                      key={`${key}-${idx}`}
                      aria-selected={selectedKey === key}
                      onClick={() => onSelectSplit(item)}
                      style={{ cursor: "pointer" }}
                    >
                      <td className="vs-mono" style={{ whiteSpace: "nowrap" }}>{item.meeting_date}</td>
                      <td>
                        <strong>{item.company_name}</strong>
                        {item.country && <span className="pb-ids">{item.country}</span>}
                      </td>
                      <td>
                        <span className="vs-mono vs-muted">#{item.item_number}</span> {item.proposal_text}
                      </td>
                      <td className="vs-mono" style={{ fontSize: 12 }}>
                        {entries.map(([ent, vote], i) => {
                          const isAgainst = vote.toLowerCase().includes("against") || vote.toLowerCase().includes("withhold");
                          return (
                            <span key={ent} style={{ marginRight: i < entries.length - 1 ? 8 : 0 }}>
                              <span className="vs-muted">{ent}:</span>{" "}
                              <strong style={{ color: isAgainst ? C_RED : C_GREEN }}>{vote}</strong>
                            </span>
                          );
                        })}
                      </td>
                      <td className="vs-mono">{item.policy_clause ? `§${item.policy_clause}` : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </article>
  );
}
