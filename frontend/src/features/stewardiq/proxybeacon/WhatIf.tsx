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
import { EmptyCard } from "../../../components/EmptyCard";
import { Icon } from "../../../components/Icon";
import { Slider } from "../../../components/ui/Slider";
import "../../../styles/proxydesk.css";
import { GAP } from "../../../lib/gap";

type Slider = { label: string; limit: "at most" | "at least"; unit: string; issue: string; parameter: string; min: number; max: number; step: number };
const SLIDERS: Slider[] = [
  { label: "Board seats, non-executive", limit: "at most", unit: "", issue: "board.overboarding", parameter: "max_mandates_non_executive", min: 1, max: 10, step: 1 },
  { label: "Independent directors", limit: "at least", unit: " %", issue: "board.independence", parameter: "min_independent_pct", min: 0, max: 100, step: 5 },
  { label: "Attendance", limit: "at least", unit: " %", issue: "board.attendance", parameter: "min_attendance_pct", min: 50, max: 100, step: 5 },
  { label: "CEO pay against peers", limit: "at most", unit: " of 100", issue: "pay.quantum", parameter: "max_peer_percentile", min: 50, max: 100, step: 1 },
  { label: "Same auditor", limit: "at most", unit: " years", issue: "audit.auditor_tenure", parameter: "max_auditor_tenure_years", min: 5, max: 30, step: 1 },
  { label: "Non-audit to audit fees", limit: "at most", unit: "", issue: "audit.non_audit_fees", parameter: "max_non_audit_to_audit_ratio", min: 0, max: 2, step: 0.1 },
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
  const moved = values !== null;
  return (
    <>
      {policy.isPending && <p className="muted loading" role="status">Loading the guidelines…</p>}
      {policy.isError && <LoadError what="The guidelines" error={policy.error} />}
      {!canSimulate && me != null && <p className="muted">Simulation needs role analyst</p>}
      {active && (
        <>
          <div className="pb-whatif-head">
            <p className="muted">Move a limit and see which vote recommendations would change. Nothing is saved.</p>
            <button type="button" className="secondary" disabled={!canSimulate || !moved} onClick={() => setValues(null)}><Icon name="Refresh" />Back to the limits in force</button>
          </div>
          <div className="pb-whatif">
            <section aria-label="Limits" className="pb-thresholds">
              <h2>Limits</h2>
              {SLIDERS.map((s) => {
                const base = activeValue(active, s);
                return (
                  <div key={s.parameter} className="pb-slider">
                    <span><span>{s.label}</span><small className="muted">{s.limit}{GAP}{base === null ? "not set in force" : `in force ${shown(base, s.step)}${s.unit}`}</small></span>
                    <Slider name={s.label} min={s.min} max={s.max} step={s.step} disabled={!canSimulate} value={current(s)} onChange={(v) => setValues({ ...(values ?? {}), [s.parameter]: v })} />
                    <strong className="pb-value" data-moved={base !== current(s) || undefined}>{shown(current(s), s.step)}</strong>
                  </div>
                );
              })}
            </section>
            {canSimulate && (
              <section aria-label="Changed recommendations">
                {preview.error && <p className="error-text" role="alert">{errorDetail(preview.error)}</p>}
                {result && (
                  <>
                    <h2>{result.changed.length} of {result.changed.length + result.unchanged} recommendations change</h2>
                    {result.changed.length === 0 ? (
                      moved
                        ? <p className="muted">No recommendation changes with these limits.</p>
                        : <EmptyCard title="All limits as in force" text="Move a limit on the left, for example board seats to 2." />
                    ) : (
                      <div className="table-wrap">
                        <table className="pb-table">
                          <thead><tr><th>Company</th><th>Item</th><th>In force</th><th>Simulated</th><th>Because of</th></tr></thead>
                          <tbody>
                            {result.changed.map((c) => (
                              <tr key={c.item_id}><td>{c.company_name}</td><td>{c.item_number}{GAP}{c.description}</td><td>{vote(c.from)}</td><td>{vote(c.to)}</td><td>{c.issue_ids.map(ruleName).join(", ")}</td></tr>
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
        </>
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
