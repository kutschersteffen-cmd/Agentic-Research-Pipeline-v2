import { Fragment, useEffect, useState } from "react";
import { api } from "../api/client";
import { activatable } from "../lib/activatable";
import type { RiskResults } from "../types";

type Label = RiskResults["results"][number]["label"];

// Chip and Exposure wording, in the order the chips show (spec theme-risk-mode, slice 4).
const LABELS: [Label, string][] = [
  ["exposed_disclosed", "Disclosed"],
  ["exposed_undisclosed", "Not disclosed"],
  ["not_exposed", "Not exposed"],
  ["not_assessed", "Not assessed"],
];
const LABEL_TEXT = Object.fromEntries(LABELS) as Record<Label, string>;
const MITIGATION_TEXT = { stated: "stated", none_stated: "none" } as const;

/** The Risk exposure region of a risk theme run; renders nothing for an activity run. */
export function ThemeRiskRegion({ runId }: { runId: string }) {
  const [risk, setRisk] = useState<RiskResults | "error" | null>(null);
  const [isRisk, setIsRisk] = useState(false);
  const [only, setOnly] = useState<Label | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    setIsRisk(false);
    setRisk(null);
    setOnly(null);
    setExpanded(null);
    api
      .getRun(runId)
      .then((m) => {
        if (!current || (m as { params?: { mode?: string } })?.params?.mode !== "risk") return;
        setIsRisk(true);
        return api.getThemeRisk(runId).then(
          (r) => current && setRisk(r),
          () => current && setRisk("error"),
        );
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [runId]);

  if (!isRisk) return null;
  const rows = risk && risk !== "error" ? risk.results.filter((r) => !only || r.label === only) : [];

  return (
    <section className="card" aria-labelledby="risk-exposure-heading">
      <h2 id="risk-exposure-heading">Risk exposure</h2>
      {risk === "error" && <p className="error-text">Risk results could not be loaded.</p>}
      {risk && risk !== "error" && (
        <>
          <div role="group" aria-label="Filter by exposure" className="filter-chips">
            {LABELS.filter(([k]) => risk.counts[k] > 0).map(([k, text]) => (
              <button key={k} type="button" className="filter-chip" aria-pressed={only === k} onClick={() => setOnly(only === k ? null : k)}>
                {`${text} ${risk.counts[k]}`}
              </button>
            ))}
          </div>
          <p className="help-text">“Not disclosed” means the company does not name the risk, but its documents show it is exposed.</p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Company</th>
                  <th>Exposure</th>
                  <th>Channels</th>
                  <th>Mitigation</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const open = expanded === r.company_id;
                  const d = r.disclosure;
                  return (
                    <Fragment key={r.company_id}>
                      <tr {...activatable(() => setExpanded(open ? null : r.company_id), open)} className="clickable-row">
                        <td>{r.name}</td>
                        <td>{LABEL_TEXT[r.label]}</td>
                        <td>{r.channels.length ? r.channels.join(", ") : "–"}</td>
                        <td>{r.mitigation ? MITIGATION_TEXT[r.mitigation] : "–"}</td>
                      </tr>
                      {open && (
                        <tr>
                          <td colSpan={4} className="detail-cell">
                            {d ? (
                              <>
                                <p>Named as a risk: “{d.quote}”</p>
                                <p className="muted">
                                  Found in: {d.where === "document" ? "document text" : "risk section"}
                                  {d.page != null && `, page ${d.page}`}
                                </p>
                                {(r.mitigation_quotes ?? []).map((q, i) => (
                                  <p key={i}>Stated mitigation: “{q}”</p>
                                ))}
                              </>
                            ) : (
                              <p>Not named as a risk in the documents checked.</p>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
