import { ScreenHead } from "../../components/ScreenHead";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import {
  COMPANY_TABS, PRESET_LABEL, REGIONS, REGION_SHORT, companyTab, fmtPct, workbench,
  type CompanyDetail, type CompanyTab,
} from "../../lib/transitionWorkbench";
import { CLIMATE_FRAMEWORK, assessApi, companyScreenHref, useFrameworkChoice } from "../../lib/frameworkAssess";
import { FrameworkSwitch } from "./FrameworkSwitch";
import { ActionsAndBarriers, Overview } from "./FrameworkCompanyTabs";
import { RatingMark, SegBar, StatusMark } from "./marks";
import { segments } from "../../lib/transitionWorkbench";

/** Tabs the company screen shows for a framework other than Climate transition: the older ones read its project. */
const FRAMEWORK_TABS: CompanyTab[] = ["overview", "actions"];

/** Screen 1 company page (`#/transition/company/<ref>?tab=<key>&fw=<framework_id>`): one issuer in a framework. Climate
 * transition keeps the older dimension tabs; every framework has Overview and Actions and barriers (spec design-studio-part2, slice 9). */
export function CompanyTransition({ companyRef }: { companyRef: string }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { frameworks, chosen, select } = useFrameworkChoice();
  const climate = chosen === CLIMATE_FRAMEWORK;
  const wanted = companyTab(new URLSearchParams(location.search).get("tab"));
  const tab = climate || FRAMEWORK_TABS.includes(wanted) ? wanted : "overview";
  const legacy = useQuery({ queryKey: ["transition", "company", companyRef], queryFn: () => workbench.company(companyRef), enabled: climate });
  const framework = useQuery({ queryKey: ["framework-company", chosen, companyRef], queryFn: () => assessApi.company(chosen, companyRef) });
  const others = useQuery({ queryKey: ["framework-companies", chosen], queryFn: () => assessApi.companies(chosen), enabled: !climate });
  const go = (ref: string, t: CompanyTab) => navigate(companyScreenHref(ref, chosen, t).slice(1));
  const d = legacy.data;
  const f = framework.data;
  const head = climate ? d : f;
  const company = (climate ? d?.company : f?.company) ?? "Company";
  const choices = climate ? d?.companies : others.data?.companies;
  const error = (climate ? legacy.error : null) ?? framework.error;
  const tabs = COMPANY_TABS.filter(([key]) => climate || FRAMEWORK_TABS.includes(key));
  return (
    <div className="page ti-page scr-page">
      <ScreenHead
        crumbs={[["Plan assessment", "#/transition/plans"], [company]]}
        title={company}
        id={head ? [head.sector, head.region, head.issuer_ref].filter(Boolean).join(" · ") : undefined}
        aside={choices && choices.length > 1 && (
          <label className="ti-switch">
            Company{" "}
            <select value={companyRef} onChange={(e) => go(e.target.value, tab)}>
              {choices.map((c) => <option key={c.issuer_ref} value={c.issuer_ref}>{c.company}</option>)}
            </select>
          </label>
        )}
      />
      <FrameworkSwitch frameworks={frameworks} chosen={chosen} onSelect={select} />
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {!error && (climate ? !d || !f : !f) && <p className="muted" role="status">Loading…</p>}
      {!error && f && (!climate || d) && (
        <>
          <div className="sub-nav ti-tabs" role="tablist" aria-label="Dimensions">
            {tabs.map(([key, label]) => (
              <button key={key} type="button" role="tab" id={`tab-${key}`} aria-selected={key === tab} aria-controls="ti-tabpanel"
                className={key === tab ? "nav-tab active" : "nav-tab"} onClick={() => go(companyRef, key)}>
                {label}
              </button>
            ))}
          </div>
          <section id="ti-tabpanel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="ti-panel">
            {tab === "overview" && <Overview d={f} />}
            {tab === "actions" && <ActionsAndBarriers d={f} frameworkId={chosen} />}
            {d && tab === "walk-talk" && <WalkTalk d={d} />}
            {d && tab === "capex" && <Capex d={d} />}
            {d && tab === "redlines" && <Redlines d={d} />}
            {d && tab === "coverage" && <Coverage d={d} />}
          </section>
        </>
      )}
    </div>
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
