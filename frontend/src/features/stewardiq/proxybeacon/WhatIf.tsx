import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { useMe } from "../../../lib/reviewer";
import { DeskTabs } from "./DeskTabs";
import { withParameters } from "./guidelines";
import { DIRECTION } from "./engine/labels";
import { ruleName } from "./reviews";
import { errorDetail, voteKeys, votesApi, type Guidelines } from "./votes";
import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/proxybeacon.css";
import { LoadError } from "../../../components/LoadError";
import "../../../styles/proxydesk.css";

type Slider = { label: string; issue: string; parameter: string; min: number; max: number; step: number };
const SLIDERS: Slider[] = [
  { label: "Max board seats, non-executive", issue: "board.overboarding", parameter: "max_mandates_non_executive", min: 1, max: 10, step: 1 },
  { label: "Min independent directors, %", issue: "board.independence", parameter: "min_independent_pct", min: 0, max: 100, step: 5 },
  { label: "Min attendance, %", issue: "board.attendance", parameter: "min_attendance_pct", min: 50, max: 100, step: 5 },
  { label: "Max CEO pay percentile", issue: "pay.quantum", parameter: "max_peer_percentile", min: 50, max: 100, step: 1 },
  { label: "Max auditor tenure, years", issue: "audit.auditor_tenure", parameter: "max_auditor_tenure_years", min: 5, max: 30, step: 1 },
  { label: "Max non-audit to audit fees", issue: "audit.non_audit_fees", parameter: "max_non_audit_to_audit_ratio", min: 0, max: 2, step: 0.1 },
];

/** A value with the decimals of the slider's step: 1.0 for 0.1 steps, 50 for 5. */
const shown = (v: number, step: number): string => v.toFixed(String(step).split(".")[1]?.length ?? 0);

/** A recommendation as the ballot shows it: AGAINST, OPEN. */
const vote = (key: string): string => DIRECTION[key] ?? key;

const activeValue = (g: Guidelines, s: Slider): number | null => {
  const v = g.positions.find((p) => p.issue_id === s.issue)?.parameters[s.parameter];
  return typeof v === "number" ? v : null;
};

/** Interactive threshold simulator body (shared by `#/whatif` and Policy & Backtest's What-If sub-view). */
export function WhatIfBody() {
  const me = useMe();
  const canSimulate = me != null && me.role !== "viewer";
  const policy = useQuery({ queryKey: voteKeys.policy, queryFn: votesApi.policy });
  const active = policy.data?.active;
  const [values, setValues] = useState<Record<string, number> | null>(null); // null: the active values
  const preview = useMutation({ mutationFn: (content: Guidelines) => votesApi.preview(content) });
  const run = preview.mutate;

  // The six values at the active version, until a slider moves; a null parameter starts at its minimum.
  const current = (s: Slider): number => values?.[s.parameter] ?? activeValue(active!, s) ?? s.min;
  useEffect(() => {
    if (!active || !canSimulate) return;
    const changes: Record<string, Record<string, unknown>> = {};
    for (const s of SLIDERS) (changes[s.issue] ??= {})[s.parameter] = values?.[s.parameter] ?? activeValue(active, s) ?? s.min;
    const timer = setTimeout(() => run(withParameters(active, changes)), values ? 300 : 0);
    return () => clearTimeout(timer);
  }, [active, canSimulate, values, run]);

  const result = preview.data;
  return (
    <>
      {policy.isPending && <p className="muted loading" role="status">Loading the guidelines…</p>}
      {policy.isError && <LoadError what="The guidelines" error={policy.error} />}
      {!canSimulate && me != null && <p className="muted">Simulation needs role analyst</p>}
      {active && (
        <div className="pb-whatif">
          <section aria-label="Thresholds" className="pb-thresholds">
            <h2>Thresholds</h2>
            {SLIDERS.map((s) => {
              const base = activeValue(active, s);
              return (
                <label key={s.parameter} className="pb-slider">
                  <span>{s.label} <strong>{shown(current(s), s.step)}</strong></span>
                  <span className="pb-range">{s.min}<input type="range" aria-label={s.label} min={s.min} max={s.max} step={s.step} disabled={!canSimulate} value={current(s)}
                    onChange={(e) => setValues({ ...(values ?? {}), [s.parameter]: Number(e.target.value) })} />{s.max}</span>
                  <span className="muted">{base === null ? "Active version: not set" : base === current(s) ? <>&nbsp;</> : `Active version: ${shown(base, s.step)}`}</span>
                </label>
              );
            })}
            <button type="button" className="secondary" disabled={!canSimulate || values === null} onClick={() => setValues(null)}>Reset to active version</button>
          </section>
          {canSimulate && (
            <section aria-label="Flipped recommendations">
              {preview.error && <p className="error-text" role="alert">{errorDetail(preview.error)}</p>}
              {result && (
                <>
                  <h2>Flipped recommendations ({result.changed.length})</h2>
                  <p className="muted">{result.changed.length + result.unchanged} items in scope</p>
                  {result.changed.length === 0 ? <p>No recommendation changes with these thresholds.</p> : (
                    <div className="table-wrap">
                      <table className="pb-table">
                        <thead><tr><th>Company</th><th>Item</th><th>Active</th><th>Simulated</th><th>Because of</th></tr></thead>
                        <tbody>
                          {result.changed.map((c) => (
                            <tr key={c.item_id}><td>{c.company_name}</td><td>{c.item_number} · {c.description}</td><td>{vote(c.from)}</td><td>{vote(c.to)}</td><td>{c.issue_ids.map(ruleName).join(", ")}</td></tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </section>
          )}
        </div>
      )}
    </>
  );
}

/** `#/whatif`: move a threshold and see which recommendations would flip. Nothing is saved. */
export function WhatIf() {
  return (
    <section className="page scr scr-page pb-page st-meridian pb-argus">
      <ArgusScreenHead title="What-If Simulator">
        <a className="st-ghost pb-to-policy" href="#/proxybeacon/policy">Policy and backtest</a>
      </ArgusScreenHead>
      <DeskTabs tab="whatif" />
      <WhatIfBody />
    </section>
  );
}
