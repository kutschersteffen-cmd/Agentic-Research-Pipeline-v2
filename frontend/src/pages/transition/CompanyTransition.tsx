import { sameInAll } from "../../lib/columns";
import { LoadError } from "../../components/LoadError";
import { Icon } from "../../components/Icon";
import { ScreenHead } from "../../components/ScreenHead";
import { Fold } from "../../components/workbench/Fold";
import { Dumbbell } from "./PlanAnalysis";
import { Select } from "../../components/ui/Select";
import { Switch } from "../../components/ui/Switch";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  COMPANY_TABS, PRESET_LABEL, REGIONS, REGION_SHORT, REVIEW_LABEL, VERDICT_LABEL, companyHref, companyTab, conditionHref, factCitation, fmtPct, redlineState, segments, workbench,
  type Citation, type CompanyDetail, type CompanyTab, type EvidenceAudit,
} from "../../lib/transitionWorkbench";
import { PanelShowContext, type PanelSelection } from "../../lib/contextPanel";
import { useSourceViewer } from "./DocViewer";
import { useListSearch } from "../../lib/useListSearch";
import { RatingMark, SegBar, StatusMark } from "./marks";
import { apiMessage, isNotFound } from "../../lib/apiError";
import "../../styles/barriersPlans.css";
import { GAP } from "../../lib/gap";

/** The company page of Plan Assessments (`#/transition/company/<ref>?tab=<key>`): one company across five tabs. The old tab ids
 * (`walk-talk`, `coverage`, `capex`) open the tab that took their place. */
export function CompanyTransition({ companyRef }: { companyRef: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const tab = companyTab(new URLSearchParams(location.search).get("tab"));
  // Not ["transition", "company", ref]: the Companies page keeps another shape under that key.
  const q = useQuery({ queryKey: ["transition", "plan-assessment", companyRef], queryFn: () => workbench.company(companyRef), placeholderData: keepPreviousData });
  const audit = useQuery({ queryKey: ["transition", "evidence", companyRef], queryFn: () => workbench.evidenceAudit(companyRef), enabled: tab === "questions" || tab === "actions" });
  const go = (ref: string, t: CompanyTab) => navigate(companyHref(ref, t).slice(1));
  const d = q.data;
  return (
    <div className="page ti-page scr-page ds-page">
      <ScreenHead reportTitle title={d?.company ?? "Company"} above={[{ label: "Plan Assessments", href: "#/transition/plans" }]} />
      {d && (
        <div className="page-sub ti-company-line">
          {d.companies.length > 1 && (
            <label className="scr-aside ti-check">
              Company
              <Select value={companyRef} options={d.companies.map((c) => ({ value: c.issuer_ref, label: c.company }))} onChange={(ref) => go(ref, tab)} />
            </label>
          )}
          <p className="scr-id">{[d.sector, d.region, d.issuer_ref.startsWith("isin_") ? `ISIN ${d.issuer_ref.slice(5)}` : null].filter(Boolean).join(", ")}</p>
          <a className="button-link secondary ti-all" href="#/transition/plans">All companies</a>
        </div>
      )}
      {q.isError && (isNotFound(q.error) ? <p className="error-text" role="alert">There is no plan assessment for this company.</p> : <LoadError what="The plan assessment" error={q.error} />)}
      {q.isPending && <p className="muted loading" role="status">Loading…</p>}
      {d && (
        <>
          <div className="tabs" role="tablist" aria-label="Company">
            {COMPANY_TABS.map(([key, label]) => (
              <button key={key} type="button" role="tab" id={`tab-${key}`} aria-selected={key === tab} aria-controls="ti-tabpanel"
                className={key === tab ? "nav-tab active" : "nav-tab"} onClick={() => go(companyRef, key)}>
                {label}
              </button>
            ))}
          </div>
          <section id="ti-tabpanel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="ti-panel">
            {tab === "overview" && <Overview d={d} onTab={(t) => go(companyRef, t)} />}
            {tab === "questions" && <Questions d={d} audit={audit.data} auditError={audit.isError ? apiMessage(audit.error) : null} />}
            {tab === "money" && <Capex d={d} />}
            {tab === "redlines" && <Redlines d={d} />}
            {tab === "actions" && <Actions d={d} audit={audit.data} auditError={audit.isError ? apiMessage(audit.error) : null} />}
          </section>
        </>
      )}
    </div>
  );
}

const answer = (v: unknown) => (v === true ? "Yes" : v === false ? "No" : v == null || v === "" ? "—" : String(v));

function Tile({ value, label }: { value: string; label: string }) {
  return <div className="stat-tile"><span className="stat-value">{value}</span><span className="stat-label">{label}</span></div>;
}

/** Says and does in words: how far apart the two points are. */
function gapSentence(walk: number | null, talk: number | null): string {
  if (walk == null || talk == null) return "Both values are needed to compare words and action.";
  const apart = `${Math.round(Math.abs(talk - walk) * 10) / 10} points apart`;
  if (Math.abs(talk - walk) < 5) return `Words and action are close: ${apart}.`;
  return talk > walk ? `The plan says more than the company does: ${apart}.` : `The company does more than its plan says: ${apart}.`;
}

function Overview({ d, onTab }: { d: CompanyDetail; onTab: (t: CompanyTab) => void }) {
  const { walk_pct: walk, talk_pct: talk } = d.walk_talk;
  const answered = d.walk_talk_indicators.filter((i) => i.answer != null).length;
  const bench = d.capex_detail.benchmark.low_carbon_capex_pct;
  const own = d.capex_detail.ry_pct;
  const sets = Object.entries(d.coverage.presets);
  return (
    <>
      <div className="stat-tile-grid">
        <Tile value={fmtPct(walk)} label="does (walk)" />
        <Tile value={fmtPct(talk)} label="says (talk)" />
        <Tile value={`${answered} of ${d.walk_talk_indicators.length}`} label="questions answered" />
        <Tile value={["no rule", "not checked"].includes(redlineState(d.redlines).kind) ? "—" : String(d.redlines.breached)} label="red lines crossed" />
      </div>
      <div className="ti-compare">
        <div className="card ti-card" data-box="card">
          <h2>Says and does</h2>
          {walk != null && talk != null && <Dumbbell does={walk} says={talk} />}
          <p>{gapSentence(walk, talk)}</p>
          <div className="ti-card-foot"><button type="button" className="secondary" onClick={() => onTab("questions")}><Icon name="Document" />See the questions</button></div>
        </div>
        <div className="card ti-card" data-box="card">
          <h2><Icon name="Finance" />Capital spending</h2>
          <p>{bench == null ? "The sector pathway sets no benchmark." : `Benchmark for ${d.sector ?? "the sector"}: ${fmtPct(bench)} of spending in line with the pathway.`}</p>
          <p className="muted">{own == null ? "The company's own share is missing." : `The company's own share is ${fmtPct(own)}${d.capex.gap_pp != null ? `, ${d.capex.gap_pp > 0 ? "+" : ""}${d.capex.gap_pp} pp to the pathway` : ""}.`}</p>
          <div className="ti-card-foot"><button type="button" className="secondary" onClick={() => onTab("money")}>Open</button></div>
        </div>
      </div>
      <h2>How complete the data is</h2>
      <ul className="ti-complete">
        {sets.map(([id, p]) => {
          const name = COMPLETE_NAME[id] ?? id;
          return (
            <li key={id}>
              <span>{name}</span>
              <span className="ti-meter" role="progressbar" aria-label={`${name}: ${fmtPct(p.pct)}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p.pct)}><i style={{ width: `${Math.max(0, Math.min(100, p.pct))}%` }} /></span>
              <span className="ti-meter-value">{fmtPct(p.pct)}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

/** The questions of the plan, one row each; a row opens its answer, how it is judged, its review state and its quote in the panel.
 * What is covered per data set, and the way to extract what is missing, stands in a fold. */
function Questions({ d, audit, auditError }: { d: CompanyDetail; audit: EvidenceAudit | undefined; auditError: string | null }) {
  const show = useContext(PanelShowContext);
  const [onlyAnswered, setOnlyAnswered] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const byId = useMemo(() => new Map((audit?.indicators ?? []).map((i) => [i.id, i])), [audit]);
  const rows = d.walk_talk_indicators.filter((i) => !onlyAnswered || i.answer != null);
  const { shown: list, search } = useListSearch(rows, (i) => `${i.question} ${i.identifier ?? i.id} ${i.category} ${i.classification} ${answer(i.answer)}`, "Search questions");
  const row = d.walk_talk_indicators.find((i) => i.id === picked) ?? null;
  const openSource = useRef<(c: Citation) => void>(() => undefined);
  const selection = useMemo<PanelSelection | null>(() => {
    if (!row) return null;
    const a = byId.get(row.id);
    const cite = a ? factCitation(a.evidence) : null;
    return {
      title: row.question,
      detail: `${d.company}, ${row.category}`,
      clearOnEscape: () => setPicked(null),
      tabs: {},
      panes: [{
        id: "answer", label: "Answer",
        content: (
          <dl className="run-facts ti-question">
            <dt>Answer</dt><dd>{answer(row.answer)}</dd>
            <dt>Review</dt><dd>{a ? REVIEW_LABEL[a.review_status] : "—"}</dd>
            <dt>Rule check</dt><dd>{a?.rule_check === "pass" ? "Passed" : a?.rule_check === "fail" ? "Failed" : "—"}</dd>
            <dt>Quote</dt>
            <dd>
              {a?.evidence?.quote ? <q>{a.evidence.quote}</q> : "—"}
              {cite ? <> <button type="button" className="link-button" onClick={() => openSource.current(cite)}>p. {cite.page}</button></> : a?.evidence?.page ? <> <span className="muted">p. {a.evidence.page}</span></> : null}
            </dd>
            <dt>How it is judged</dt><dd>{row.classification === "walk" ? "Counts as what the company does (walk)." : "Counts as what the company says (talk)."}{row.guideline && <> {row.guideline}</>}</dd>
          </dl>
        ),
      }],
    };
  }, [row, byId, d.company]);
  const open = useSourceViewer([], selection);
  useEffect(() => { openSource.current = open; }, [open]);
  const kind = sameInAll(list, (i) => i.classification);
  return (
    <>
      <div className="toolbar ti-filters">
        <label className="ti-check">Answered only <Switch on={onlyAnswered} label="Answered only" onChange={setOnlyAnswered} /></label>
        <span className="muted">{d.walk_talk_indicators.filter((i) => i.answer != null).length} of {d.walk_talk_indicators.length} answered{kind ? `${GAP}all count as ${kind}` : ""}</span>
      </div>
      {search}
      {auditError && <p className="error-text" role="alert">{auditError}</p>}
      <div className="scroll-box scroll-groups" role="region" aria-label="Indicators" tabIndex={0}>
        <table className="data-table ti-indicators phone-rows">
          <thead><tr><th>Question</th><th>Answer</th>{!kind && <th>Walk / talk</th>}<th>Review</th></tr></thead>
          <tbody>
            {list.map((i) => (
              <tr key={i.id} aria-selected={picked === i.id} onClick={() => { setPicked(i.id); show(); }}>
                <td className="detail-cell" title={i.identifier ?? i.id}><button type="button" className="link-button" onClick={(e) => { e.stopPropagation(); setPicked(i.id); show(); }}>{i.question}</button><div className="muted ti-sub ti-cap">{i.category}</div></td>
                <td className="mono" data-label="Answer">{answer(i.answer)}</td>
                {!kind && <td className="mono" data-label="Walk / talk">{i.classification}</td>}
                <td data-label="Review">{byId.get(i.id) ? REVIEW_LABEL[byId.get(i.id)!.review_status] : "—"}</td>
              </tr>
            ))}
            {list.length === 0 && <tr><td colSpan={kind ? 3 : 4} className="muted">No question matches.</td></tr>}
          </tbody>
        </table>
      </div>
      <Fold title="Coverage by data set" summary={`${fmtPct(d.coverage.pct)} overall${d.coverage.pct < 50 ? ", provisional below 50 %" : ""}`}>
        <Coverage d={d} />
      </Fold>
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
          <p><a href="#/transitionBarrier?tab=pathways">Open the sector pathways</a></p>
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
        {prices && <p className="muted mono">{prices.group}: {Object.entries(prices.prices).map(([y, v]) => `${y} ${v}`).join(GAP)} USD/t</p>}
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
                        {c ? <><a href={conditionHref(b.code)}><RatingMark rating={c.rating} /></a>{c.status !== "bundled" && <> <StatusMark status={c.status} /></>}</> : <span className="muted">—</span>}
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

function Actions({ d, audit, auditError }: { d: CompanyDetail; audit: EvidenceAudit | undefined; auditError: string | null }) {
  const levers = audit?.levers ?? d.levers;
  const abatement = audit?.abatement_on_l_or_m_tech_pct ?? d.abatement_on_l_or_m_tech_pct;
  return (
    <div className="card ti-card">
      <h2>Levers against the tech barriers</h2>
      {auditError && <p className="error-text" role="alert">{auditError}</p>}
      <p data-testid="abatement-at-risk"><span className="ti-figure ti-figure-sm">{abatement == null ? "—" : `${abatement.toFixed(1)}%`}</span> <span className="muted">of the promised abatement rests on technology with low or moderate feasibility</span></p>
      {levers.length === 0 ? <p className="muted">No levers recorded for this company.</p> : (
        <div className="table-wrap">
          <table className="data-table ti-lever-table phone-rows">
            <thead><tr><th>Lever</th><th>Status and region</th><th>Share of abatement</th><th>Capex allocated / needed</th><th>Barriers</th><th>Verdict</th></tr></thead>
            <tbody>
              {levers.map((l, i) => (
                <tr key={i}>
                  <td data-label="Lever">{l.name ?? "—"}{l.matched_criterion && <> <a className="mono ti-sub" href={conditionHref(l.matched_criterion)}>{l.matched_criterion}</a></>}</td>
                  <td data-label="Status and region">{l.status ?? "—"}, <span className="mono">{l.region ? REGION_SHORT[l.region] : "—"}</span></td>
                  <td className="mono" data-label="Share of abatement">{fmtPct(l.promised_abatement_share)}</td>
                  <td className="mono" data-label="Capex">{l.capex_allocated ?? "—"} / {l.capex_needed ?? "—"}</td>
                  <td data-label="Barriers">
                    <ul className="ti-barrier-list">
                      {BARRIERS.map(([k, label]) => {
                        const b = l.barriers?.[k] ?? (k === "tech" && l.tech_rating ? { criterion_code: l.matched_criterion ?? "", rating: l.tech_rating } : null);
                        return <li key={k} title={`${label} barrier${b?.criterion_code ? ` ${b.criterion_code}` : ""}`}><span className="muted">{label}</span> {b?.rating ? <RatingMark rating={b.rating} /> : <span className="muted">—</span>}</li>;
                      })}
                    </ul>
                  </td>
                  <td data-label="Verdict"><span className={`ti-verdict ti-verdict-${l.verdict}`}>{VERDICT_LABEL[l.verdict]}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const BARRIERS = [["tech", "Technology"], ["regulatory", "Regulation"], ["demand", "Demand"]] as const;

/** The names of the bars of `How complete the data is`. */
const COMPLETE_NAME: Record<string, string> = {
  transition_plan_indicators: "Plan questions",
  sch_transition_capex: "Capital spending",
  sch_transition_plan_actions: "Actions",
  sch_transition_delivery_kpis: "Key figures",
};

const PRESET_TITLE: Record<string, string> = {
  transition_plan_indicators: "Plan indicators",
  sch_transition_capex: "Transition capex",
  sch_transition_plan_actions: "Plan actions",
  sch_transition_delivery_kpis: "Delivery KPIs",
};

function Coverage({ d }: { d: CompanyDetail }) {
  const company = new URLSearchParams({ name: d.company, ...(d.issuer_ref.startsWith("isin_") && { isin: d.issuer_ref.slice(5) }) });
  return (
    <>
      <p><span className="ti-figure ti-figure-sm">{fmtPct(d.coverage.pct)}</span> <span className="muted">overall coverage{d.coverage.pct < 50 ? `${GAP}provisional below 50%` : ""}</span></p>
      <div className="ti-cov-grid">
        {Object.entries(d.coverage.presets).map(([id, p]) => (
          <div key={id} className="card ti-card">
            <h2 className="ti-cov-title" title={id}>{PRESET_TITLE[id] ?? PRESET_LABEL[id] ?? id}</h2>
            <p className="muted">{fmtPct(p.pct)} covered</p>
            <SegBar lit={segments(p.pct)} />
            {p.missing.length > 0 && <p className="muted ti-sub">{p.missing.length} missing: <span className="mono ti-wrap">{p.missing.slice(0, 6).join(", ")}{p.missing.length > 6 ? " …" : ""}</span></p>}
            {p.missing.length > 0 && <a href={`#/argus/new/${encodeURIComponent(id)}?${company}`}>Extract Missing in Argus</a>}
          </div>
        ))}
      </div>
    </>
  );
}
