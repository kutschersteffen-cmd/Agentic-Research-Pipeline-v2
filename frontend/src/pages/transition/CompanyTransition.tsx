import { useState } from "react";
import { ScreenHead } from "../../components/ScreenHead";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import {
  COMPANY_TABS,
  PILLARS,
  PILLAR_LABEL,
  PRESET_LABEL,
  REGIONS,
  REGION_SHORT,
  VERDICT_LABEL,
  companyTab,
  fmtPct,
  fmtScore,
  segments,
  workbench,
  type CompanyDetail,
  type CompanyTab,
  type Rating,
} from "../../lib/transitionWorkbench";
import { RatingMark, SegBar, StatusMark } from "./marks";

function returnTarget(from: string | null): { href: string; label: string } | null {
  if (!from) return null;
  if (from.startsWith("argus:")) {
    const flowId = from.slice("argus:".length);
    return flowId ? { href: `#/argus/${encodeURIComponent(flowId)}`, label: "← Return to Argus" } : null;
  }
  if (from.startsWith("company:")) {
    const ref = from.slice("company:".length);
    return ref ? { href: `#/companies/${encodeURIComponent(ref)}/facts`, label: "← Return to Company" } : null;
  }
  if (from === "stewardiq") {
    return { href: "#/stewardship/workbench", label: "← Return to StewardIQ" };
  }
  return null;
}

/** One Canonical Cross-Workspace Transition Assessment Screen (`#/transition/company/<ref>`). */
export function CompanyTransition({ companyRef }: { companyRef: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const params = new URLSearchParams(location.search);
  const tab = companyTab(params.get("tab"));
  const from = params.get("from");
  const backLink = returnTarget(from);

  const q = useQuery({ queryKey: ["transition", "company", companyRef], queryFn: () => workbench.company(companyRef) });
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);

  const go = (ref: string, t: CompanyTab) => {
    const next = new URLSearchParams();
    next.set("tab", t);
    if (from) next.set("from", from);
    navigate(`/transition/company/${encodeURIComponent(ref)}?${next.toString()}`);
  };

  const reapply = async () => {
    if (!q.data) return;
    setApplying(true);
    setApplyError(null);
    try {
      const updated = await workbench.applyAssessment(q.data.issuer_ref, {
        run_id: q.data.last_applied?.run_id ?? null,
        include_unreviewed: q.data.last_applied?.include_unreviewed ?? false,
      });
      qc.setQueryData(["transition", "company", companyRef], updated);
      void qc.invalidateQueries({ queryKey: ["transition", "analysis"] });
    } catch (err) {
      setApplyError((err as Error).message);
    } finally {
      setApplying(false);
    }
  };

  const d = q.data;
  const aside = (backLink || (d && d.companies.length > 1)) ? (
    <div className="ti-aside-stack">
      {backLink && <a href={backLink.href} className="ti-return-link">{backLink.label}</a>}
      {d && d.companies.length > 1 && (
        <label className="ti-switch">
          Company{" "}
          <select value={d.issuer_ref} onChange={(e) => go(e.target.value, tab)}>
            {d.companies.map((c) => <option key={c.issuer_ref} value={c.issuer_ref}>{c.company}</option>)}
          </select>
        </label>
      )}
    </div>
  ) : undefined;

  return (
    <div className="page ti-page scr-page">
      <ScreenHead
        crumbs={[["Plan Analysis", "#/transition/plans"], [d?.company ?? "Company"]]}
        title={d?.company ?? "Company"}
        id={d ? [d.sector, d.region, d.issuer_ref].filter(Boolean).join(" · ") : undefined}
        aside={aside}
      />
      {q.isError && <p className="error-text" role="alert">{(q.error as Error).message}</p>}
      {q.isPending && <p className="muted" role="status">Loading…</p>}
      {d && (
        <>
          {d.overall_score && (
            <ExecutiveHeader d={d} applying={applying} applyError={applyError} onReapply={() => void reapply()} />
          )}
          <div className="sub-nav ti-tabs" role="tablist" aria-label="Dimensions">
            {COMPANY_TABS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                id={`tab-${key}`}
                aria-selected={key === tab}
                aria-controls="ti-tabpanel"
                className={key === tab ? "nav-tab active" : "nav-tab"}
                onClick={() => go(d.issuer_ref, key)}
              >
                {label}
              </button>
            ))}
          </div>
          <section id="ti-tabpanel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="ti-panel">
            {tab === "overview" && <Overview d={d} />}
            {tab === "walk-talk" && <WalkTalk d={d} />}
            {tab === "capex" && <Capex d={d} />}
            {tab === "redlines" && <Redlines d={d} />}
            {tab === "actions" && <Actions d={d} />}
            {tab === "coverage" && <Coverage d={d} />}
          </section>
        </>
      )}
    </div>
  );
}

function ExecutiveHeader({
  d,
  applying,
  applyError,
  onReapply,
}: {
  d: CompanyDetail;
  applying: boolean;
  applyError: string | null;
  onReapply: () => void;
}) {
  const ov = d.overall_score!;
  return (
    <section className="ti-exec-header" aria-label="Transition Assessment Summary">
      <div className="ti-exec-top">
        <div className="ti-waterfall" aria-label="Score Waterfall">
          <div className="ti-wf-step">
            <span className="ti-wf-label">Raw</span>
            <span className="ti-wf-val" data-testid="score-raw">{fmtScore(ov.raw_score)}</span>
          </div>
          <span className="ti-wf-arrow" aria-hidden="true">→</span>
          <div className="ti-wf-step">
            <span className="ti-wf-label">Penalties</span>
            <span className="ti-wf-val" data-testid="score-penalty">−{fmtScore(ov.flag_penalty)}</span>
          </div>
          <span className="ti-wf-arrow" aria-hidden="true">→</span>
          <div className="ti-wf-step">
            <span className="ti-wf-label">Barrier Cap</span>
            <span className="ti-wf-val" data-testid="score-cap">{ov.barrier_cap != null ? fmtScore(ov.barrier_cap) : "Off"}</span>
          </div>
          <span className="ti-wf-arrow" aria-hidden="true">→</span>
          <div className="ti-wf-step ti-wf-step-final">
            <span className="ti-wf-label">Final Overall Score</span>
            <span className="ti-wf-val" data-testid="score-final">{fmtScore(ov.final_score)}</span>
          </div>
        </div>
        <div className="ti-exec-badges">
          <span className="ti-grade-chip" data-testid="letter-rating">Rating {ov.letter_rating}</span>
          <span className="ti-grade-chip" data-testid="stewardiq-grade">StewardIQ {ov.stewardiq_grade}</span>
          {ov.provisional && <span className="proposed-tag ti-status" data-testid="provisional-pill">Provisional</span>}
          <button type="button" className="secondary" disabled={applying} onClick={onReapply}>
            {applying ? "Re-applying…" : "Re-apply from latest Argus facts"}
          </button>
        </div>
      </div>

      <div className="ti-conclusion-bar">
        <div>
          <span className="ti-conclusion-title" data-testid="conclusion-label">{ov.conclusion_label}</span>
          <span className="muted ti-sub"> · {ov.maturity_tier} Plan / {ov.feasibility_tier} Feasibility</span>
        </div>
        {d.last_applied?.applied_at && (
          <span className="muted mono ti-sub" data-testid="last-applied-at">
            Last applied {d.last_applied.applied_at.slice(0, 19).replace("T", " ")} UTC
          </span>
        )}
      </div>

      {applyError && <p className="error-text" role="alert">{applyError}</p>}

      <div className="ti-pillar-strip" aria-label="Four-Pillar Feasibility">
        {PILLARS.map((p) => {
          const score = d.pillar_feasibility?.[p];
          const rating = d.pillar_ratings?.[p];
          const isBinding = ov.binding_pillar === p;
          return (
            <div
              key={p}
              className={`ti-pillar-tile${isBinding ? " ti-pillar-tile-binding" : ""}`}
              data-testid={`pillar-${p}`}
            >
              <div>
                <div>{PILLAR_LABEL[p]}</div>
                <div className="muted mono ti-sub">{score != null ? fmtScore(score) : "—"}</div>
              </div>
              <div className="ti-exec-badges">
                {rating && (rating === "H" || rating === "M" || rating === "L") ? (
                  <RatingMark rating={rating as Rating} />
                ) : (
                  <span className="muted mono ti-sub">{rating ?? "—"}</span>
                )}
                {isBinding && <span className="ti-binding-tag">Binding</span>}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Overview({ d }: { d: CompanyDetail }) {
  const ov = d.overall_score;
  const dims = d.component_scores ?? [];
  const findings = d.plan_findings ?? [];
  const mathFindings = d.math_audit_findings ?? [];
  return (
    <>
      <div className="ti-compare">
        <div className="card ti-card">
          <h2>Plan Credibility Components</h2>
          {dims.length === 0 ? (
            <p className="muted">No credibility component scores computed yet.</p>
          ) : (
            <div className="ti-dim-list">
              {dims.map((c) => {
                const pct = c.max_score > 0 ? Math.min(100, Math.round((c.score / c.max_score) * 100)) : 0;
                return (
                  <div key={c.dimension} className="ti-dim-row">
                    <div className="ti-dim-head">
                      <span className="ti-cap">{c.dimension}</span>
                      <span className="mono">{fmtScore(c.score)} / {fmtScore(c.max_score)}</span>
                    </div>
                    <div className="ti-dim-track" aria-hidden="true">
                      <div className="ti-dim-fill" style={{ width: `${pct}%` }} />
                    </div>
                    <div className="muted ti-sub">{c.rationale}</div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="card ti-card">
          <h2>Active Barrier Cap &amp; Walk / Talk</h2>
          {ov ? (
            <>
              <p className="ti-figure ti-figure-sm">
                {ov.barrier_cap != null ? `Cap ${fmtScore(ov.barrier_cap)}` : "Barrier cap disabled"}
              </p>
              <p className="muted">
                {ov.barrier_cap_reason}
                {ov.capped_by_barriers ? " · Active cap limits final score" : " · Not binding on current score"}
              </p>
              <p className="mono ti-sub muted">
                Mapped barriers: L={ov.l_barrier_count ?? 0} · M={ov.m_barrier_count ?? 0} · H={ov.h_barrier_count ?? 0} · Low exposure {fmtPct(ov.low_barrier_exposure_pct)}
              </p>
              <p className="muted">{ov.conclusion_summary}</p>
            </>
          ) : (
            <p className="muted">Apply assessment to compute barrier overlay cap.</p>
          )}
          <div className="stat-tile-grid">
            <div className="stat-tile"><span className="stat-value">{fmtPct(d.walk_talk.walk_pct)}</span><span className="stat-label">Walk</span></div>
            <div className="stat-tile"><span className="stat-value">{fmtPct(d.walk_talk.talk_pct)}</span><span className="stat-label">Talk</span></div>
          </div>
        </div>
      </div>

      <div className="card ti-card">
        <h2>Deterministic Plan Findings &amp; Climate Math Audit</h2>
        {findings.length === 0 && mathFindings.length === 0 ? (
          <p className="muted">No consistency or climate math warnings flagged.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Rule</th><th>Severity</th><th>Source</th><th>Detail</th></tr></thead>
              <tbody>
                {findings.map((f, idx) => (
                  <tr key={`plan-${f.rule_id}-${idx}`}>
                    <td className="mono">{f.rule_id}</td>
                    <td><span className={f.severity === "CRITICAL" ? "ti-breach" : "muted mono"}>{f.severity}</span></td>
                    <td className="ti-cap">{f.dimension}</td>
                    <td className="detail-cell">{f.message}</td>
                  </tr>
                ))}
                {mathFindings.map((m, idx) => (
                  <tr key={`math-${m.rule_id}-${idx}`}>
                    <td className="mono">{m.rule_id}</td>
                    <td><span className={m.severity === "CRITICAL" ? "ti-breach" : m.severity === "PASS" ? "ti-pass" : "muted mono"}>{m.severity}</span></td>
                    <td>Climate Math</td>
                    <td className="detail-cell">{m.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}

const answer = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : v == null || v === "" ? "—" : String(v));

function WalkTalk({ d }: { d: CompanyDetail }) {
  const cats = ["target", "governance", "strategy", "tracking"];
  return (
    <>
      <div className="stat-tile-grid">
        <div className="stat-tile"><span className="stat-value">{fmtPct(d.walk_talk.walk_pct)}</span><span className="stat-label">Walk</span></div>
        <div className="stat-tile"><span className="stat-value">{fmtPct(d.walk_talk.talk_pct)}</span><span className="stat-label">Talk</span></div>
        <div className="stat-tile"><span className="stat-value">{d.walk_talk_indicators.filter((i) => i.answer != null).length} / {d.walk_talk_indicators.length}</span><span className="stat-label">Indicators answered</span></div>
      </div>
      {cats.map((c) => {
        const items = d.walk_talk_indicators.filter((i) => i.category === c);
        if (!items.length) return null;
        return (
          <div key={c} className="card ti-card">
            <h2 className="ti-cap">{c}</h2>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Indicator</th><th>Walk / talk</th><th>Company answer</th><th>Expert guideline</th></tr></thead>
                <tbody>
                  {items.map((i) => (
                    <tr key={i.id}>
                      <td className="detail-cell">{i.question}<div className="muted mono ti-sub">{i.identifier ?? i.id}</div></td>
                      <td className="mono">{i.classification}</td>
                      <td className="mono">{answer(i.answer)}</td>
                      <td className="detail-cell muted">{i.guideline && <details className="ti-guideline"><summary>Show guideline</summary>{i.guideline}</details>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </>
  );
}

function Capex({ d }: { d: CompanyDetail }) {
  const c = d.capex_detail;
  const bench = c.benchmark.low_carbon_capex_pct;
  return (
    <>
      <div className="ti-compare">
        <div className="card ti-card">
          <h2>Company</h2>
          <p className="ti-figure">{fmtPct(c.ry_pct)}</p>
          <p className="muted">Low-carbon capex share, reporting year</p>
          <p className="ti-figure ti-figure-sm">{fmtPct(c.ry1_pct)}</p>
          <p className="muted">Planned, RY+1</p>
        </div>
        <div className="card ti-card">
          <h2>Sector pathway <StatusMark status={c.benchmark.status ?? "bundled"} /></h2>
          <p className="ti-figure">{fmtPct(bench)}</p>
          <p className="muted">ACT / IEA low-carbon capex benchmark, {d.sector}</p>
          {d.capex.gap_pp != null && <p className={`mono ti-gap${d.capex.gap_pp < 0 ? " ti-gap-neg" : ""}`}>Gap {d.capex.gap_pp > 0 ? "+" : ""}{d.capex.gap_pp} pp</p>}
          {c.benchmark.proposed && <p className="proposed-tag">✎ Proposed {fmtPct(c.benchmark.proposed.low_carbon_capex_pct as number)} awaiting ratification</p>}
        </div>
      </div>
      <div className="card ti-card">
        <h2>R&amp;D tests</h2>
        {c.rd_tests.length === 0 ? <p className="muted">The sector pathway sets no R&amp;D test.</p> : (
          <table className="data-table"><tbody>
            {c.rd_tests.map((t) => <tr key={t.id}><td>{t.label}</td><td className="mono">{answer(t.company_value)}</td><td className="mono muted">benchmark {t.value}%</td></tr>)}
          </tbody></table>
        )}
      </div>
      <div className="card ti-card">
        <h2>Delivery KPI trajectory</h2>
        {c.delivery_kpis.length === 0 ? <p className="muted">The sector pathway sets no delivery KPI.</p> : (
          <table className="data-table"><tbody>
            {c.delivery_kpis.map((k) => {
              const target = k.points[k.points.length - 1]?.value ?? null;
              const v = typeof k.company_value === "number" ? k.company_value : null;
              return (
                <tr key={k.id}>
                  <td>{k.label}</td>
                  <td><SegBar lit={segments(v != null && target ? (v / target) * 100 : null)} /></td>
                  <td className="mono">{answer(k.company_value)} / {target ?? "—"}</td>
                </tr>
              );
            })}
          </tbody></table>
        )}
      </div>
    </>
  );
}

function Redlines({ d }: { d: CompanyDetail }) {
  const prices = d.scenario_prices.find((p) => p.group === "advanced economies") ?? d.scenario_prices[0];
  return (
    <>
      <div className="card ti-card">
        <h2>Sector redlines</h2>
        {d.redline_checks.length === 0 ? <p className="muted">No redline applies to this sector.</p> : (
          <table className="data-table"><tbody>
            {d.redline_checks.map((r) => (
              <tr key={r.id}>
                <td>{r.label}</td>
                <td><span className={r.status === "BREACHED" ? "ti-breach" : r.status === "PASS" ? "ti-pass" : "muted"}>{r.status === "NO_DATA" ? "No data" : r.status}</span></td>
              </tr>
            ))}
          </tbody></table>
        )}
        <p className="muted">{d.redlines.breached} redline breach{d.redlines.breached === 1 ? "" : "es"} and {d.redlines.flags} consistency flag{d.redlines.flags === 1 ? "" : "s"} recorded for this issuer.</p>
      </div>
      <div className="card ti-card">
        <h2>Internal carbon price vs. IEA WEO 2024</h2>
        <p><span className="ti-figure ti-figure-sm">{d.internal_carbon_price == null ? "—" : `${d.internal_carbon_price}`}</span> <span className="muted">USD/t assumed by the company</span></p>
        {prices && <p className="muted mono">{prices.group}: {Object.entries(prices.prices).map(([y, v]) => `${y} ${v}`).join(" · ")} USD/t</p>}
      </div>
      <div className="card ti-card">
        <h2>Regional barrier exposure <span className="muted ti-sub">live, ratified ratings</span></h2>
        <div className="table-wrap">
          <table className="data-table ti-exposure">
            <thead><tr><th>Criterion</th>{REGIONS.map((r) => <th key={r}>{REGION_SHORT[r]}</th>)}</tr></thead>
            <tbody>
              {d.barrier_exposure.map((b) => (
                <tr key={b.code}>
                  <td className="detail-cell"><span className="mono">{b.code}</span> {b.criterion}<div className="muted ti-sub">{b.category}</div></td>
                  {REGIONS.map((r) => {
                    const c = b.regions[r];
                    return (
                      <td key={r} data-testid={`exposure-${b.code}-${r}`}>
                        {c ? <><a href={`#/transition/pathways/cell/${encodeURIComponent(b.code)}/${encodeURIComponent(r)}`}><RatingMark rating={c.rating} /></a>{c.status !== "bundled" && <> <StatusMark status={c.status} /></>}</> : <span className="muted">—</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

function Actions({ d }: { d: CompanyDetail }) {
  const leverAssessments = d.lever_assessments ?? [];
  const gaps = d.assumption_gaps ?? [];
  return (
    <>
      <div className="card ti-card">
        <h2>Decarbonisation levers × tech barriers</h2>
        <p><span className="ti-figure ti-figure-sm">{d.abatement_on_l_or_m_tech_pct == null ? "—" : `${d.abatement_on_l_or_m_tech_pct}%`}</span> <span className="muted">of promised abatement rests on L or M tech barriers</span></p>
        {d.levers.length === 0 ? <p className="muted">No levers recorded for this issuer.</p> : (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Lever</th><th>Region</th><th>Status</th><th>Abatement share</th><th>Capex allocated / needed</th><th>Tech barrier</th><th>Verdict</th></tr></thead>
              <tbody>
                {d.levers.map((l, i) => (
                  <tr key={i}>
                    <td>{l.name ?? "—"}</td>
                    <td className="mono">{l.region ? REGION_SHORT[l.region] : "—"}</td>
                    <td>{l.status ?? "—"}</td>
                    <td className="mono">{fmtPct(l.promised_abatement_share)}</td>
                    <td className="mono">{l.capex_allocated ?? "—"} / {l.capex_needed ?? "—"}</td>
                    <td>{l.tech_rating ? <><span className="mono muted">{l.matched_criterion}</span> <RatingMark rating={l.tech_rating} /></> : <span className="muted">—</span>}</td>
                    <td><span className={`ti-verdict ti-verdict-${l.verdict}`}>{VERDICT_LABEL[l.verdict]}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {leverAssessments.length > 0 && (
        <div className="card ti-card">
          <h2>Lever × 4-Pillar Barrier Feasibility</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Lever</th>
                  <th>Effective Feasibility</th>
                  <th>Binding Pillar</th>
                  <th>Mapped Barriers</th>
                </tr>
              </thead>
              <tbody>
                {leverAssessments.map((lv) => (
                  <tr key={lv.lever_id}>
                    <td>
                      {lv.lever_name}
                      <div className="muted mono ti-sub">{lv.status} · readiness ×{lv.readiness_multiplier.toFixed(2)}</div>
                    </td>
                    <td className="mono">{lv.effective_feasibility_score != null ? `${fmtScore(lv.effective_feasibility_score)} (${lv.feasibility_band})` : lv.feasibility_band}</td>
                    <td className="ti-cap">{lv.binding_pillar ? PILLAR_LABEL[lv.binding_pillar] : "None"}</td>
                    <td>
                      {lv.matched_barriers.length === 0 ? (
                        <span className="muted">—</span>
                      ) : (
                        lv.matched_barriers.map((lk) => (
                          <a
                            key={`${lk.indicator_code}-${lk.region}`}
                            href={`#/transition/pathways/cell/${encodeURIComponent(lk.indicator_code)}/${encodeURIComponent(lk.region)}`}
                            className="ti-barrier-btn"
                            title={`${lk.indicator_name} (${lk.region})`}
                          >
                            {lk.indicator_code}:{lk.rating}
                          </a>
                        ))
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {gaps.length > 0 && (
        <div className="card ti-card">
          <h2>Company Assumptions vs. Verified Barrier Reality</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>Metric</th><th>Region</th><th>Assumed</th><th>Verified</th><th>Assessment</th><th>Detail</th></tr>
              </thead>
              <tbody>
                {gaps.map((g, idx) => (
                  <tr key={`${g.dependency_id}-${g.region}-${idx}`}>
                    <td className="mono">{g.metric_key}</td>
                    <td>{g.region}</td>
                    <td className="mono">{g.assumed_value} {g.assumed_unit ?? ""}</td>
                    <td className="mono">{g.verified_value != null ? `${g.verified_value} ${g.verified_unit ?? ""}` : "—"}</td>
                    <td><span className={g.assessment === "optimistic_gap" ? "ti-breach" : g.assessment === "aligned" ? "ti-pass" : "muted mono"}>{g.assessment}</span></td>
                    <td className="detail-cell muted">{g.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

const PRESET_TITLE: Record<string, string> = {
  transition_plan_indicators: "Plan indicators",
  sch_transition_capex: "Transition capex",
  sch_transition_plan_actions: "Plan actions",
  sch_transition_delivery_kpis: "Delivery KPIs",
};

function Coverage({ d }: { d: CompanyDetail }) {
  return (
    <>
      <p><span className="ti-figure ti-figure-sm">{fmtPct(d.coverage.pct)}</span> <span className="muted">overall coverage{d.coverage.pct < 50 ? " · provisional below 50%" : ""}</span></p>
      <div className="ti-cov-grid">
        {Object.entries(d.coverage.presets).map(([id, p]) => (
          <div key={id} className="card ti-card">
            <h2 className="ti-cov-title" title={id}>{PRESET_TITLE[id] ?? PRESET_LABEL[id] ?? id}</h2>
            <p className="muted">{fmtPct(p.pct)} covered</p>
            <SegBar lit={segments(p.pct)} />
            {p.missing.length > 0 && <p className="muted ti-sub">{p.missing.length} missing: <span className="mono ti-wrap">{p.missing.slice(0, 6).join(", ")}{p.missing.length > 6 ? " …" : ""}</span></p>}
            {p.missing.length > 0 && <a href={`#/argus/new/${encodeURIComponent(id)}`}>Extract Missing in Argus →</a>}
          </div>
        ))}
      </div>
    </>
  );
}
