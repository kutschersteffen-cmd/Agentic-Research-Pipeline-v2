import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Icon } from "../../../../../components/Icon";
import { LoadError } from "../../../../../components/LoadError";
import { errorDetail } from "../../../../../lib/barrier";
import { dayMonth } from "../../../../../lib/issuer360";
import type { Project } from "../../../../../types";
import { useCanEdit } from "../../useCanEdit";
import { AddList } from "./AddList";
import { impactApi, impactKey, useChanges, useGoals, useImpact, type Impact, type Measure, type Portfolio, type Stage } from "./impactApi";
import { GoalLines } from "./GoalLines";
import { StageFigures } from "./StageFigures";
import { ListChecks } from "./ListChecks";
import { ListPicker, listHref, useChosen, type Chosen } from "./ListPicker";
import { amountText, ENVIRONMENT, GOALS, LEVELS, MEASURES, partName, rangeText, shareText, signed, STAGES, STATES } from "./words";
import "./impact.css";

const at = ({ portfolio, day }: Chosen) => ({ portfolio: portfolio.portfolio_id, day });

const MOST_GOALS = 6;

/** One of the four numbers a reader takes away, large, with what it means under it. */
function KeyFigure({ label, value, children }: { label: string; value: string; children: ReactNode }) {
  return <div className="aprj-figure"><dt>{label}</dt><dd className="gbi-key">{value}</dd><dd className="muted">{children}</dd></div>;
}

/** Parts of the portfolio as bars; the longest fills its track. */
function Shares({ id, title, parts, volume, note }: { id: string; title: string; parts: Impact["uses"]; volume: number; note: string }) {
  const shown = parts.filter((p) => p.share_of_volume >= 0.0005);
  const most = Math.max(...shown.map((p) => p.share_of_volume), 0);
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="aprj-sub">{title}</h2>
      {shown.length === 0 ? <p className="muted">No report says it.</p> : (
        <dl className="aprj-bars gbi-bars">
          {shown.map((p) => (
            <div key={p.name}>
              <dt>{partName(p.name)}</dt>
              <dd><span className="aprj-bar" aria-hidden="true"><i data-kind={p.name === "Unallocated" ? undefined : "approved"} style={{ width: `${(100 * p.share_of_volume) / most}%` }} /></span><span className="mono">{shareText(p.share_of_volume)}</span><span className="mono muted">EUR {amountText((p.share_of_volume * volume) / 1e6)} m</span></dd>
            </div>
          ))}
        </dl>
      )}
      <p className="muted">{note}</p>
    </section>
  );
}

function OtherMeasures({ totals }: { totals: Impact["totals"] }) {
  const others = (Object.keys(MEASURES) as Measure[]).filter((m) => m !== "ghg_avoided");
  return (
    <section aria-labelledby="gbi-others">
      <h2 id="gbi-others" className="aprj-sub">Energy</h2>
      <table className="plain-table">
        <thead><tr><th scope="col">Measure</th><th scope="col" className="gbo-num">Portfolio</th><th scope="col" className="gbo-num">Bonds</th></tr></thead>
        <tbody>
          {others.map((m) => {
            const total = totals[m]!;
            return <tr key={m}><td>{MEASURES[m].name}</td><td className="gbo-num">{total.bonds ? <><span className="mono">{amountText(total.amount)}</span> {MEASURES[m].unit}</> : "Not reported"}</td><td className="mono gbo-num">{total.bonds}</td></tr>;
          })}
        </tbody>
      </table>
    </section>
  );
}

/** The UN goals the reports name. They overlap, so no bars and no sum. */
function UnGoals({ chosen, all }: { chosen: Chosen; all: number }) {
  const { data, error } = useGoals(chosen.portfolio.portfolio_id, chosen.day);
  const [open, setOpen] = useState(false);
  if (error) return <LoadError what="The UN goals" error={error} />;
  if (!data) return null;
  const shown = open ? data.goals : data.goals.slice(0, MOST_GOALS);
  return (
    <section aria-labelledby="gbi-goals">
      <h2 id="gbi-goals" className="aprj-sub">UN goals the reports name</h2>
      {data.goals.length === 0 ? <p className="muted">No report names one.</p> : (
        <>
          <table className="plain-table">
            <thead><tr><th scope="col">Goal</th><th scope="col" className="gbo-num">Bonds</th><th scope="col" className="gbo-num">Of portfolio</th></tr></thead>
            <tbody>{shown.map((g) => <tr key={g.goal}><td>{g.goal} {GOALS[g.goal]}</td><td className="mono gbo-num">{g.bonds}</td><td className="mono gbo-num">{shareText(g.share_of_volume)}</td></tr>)}</tbody>
          </table>
          {!open && data.goals.length > MOST_GOALS && <button type="button" className="btn-ghost" onClick={() => setOpen(true)}>Show all {data.goals.length} goals</button>}
          <p className="muted">Reports of {data.bonds} of {all} bonds name goals. A bond can name several, so they do not add up.</p>
        </>
      )}
    </section>
  );
}

/** How closely the counted reports speak about the bond that is held. */
function Levels({ levels }: { levels: Impact["by_level"] }) {
  return (
    <section aria-labelledby="gbi-levels">
      <h2 id="gbi-levels" className="aprj-sub">What the counted reports speak about</h2>
      <table className="plain-table">
        <thead><tr><th scope="col">Report covers</th><th scope="col" className="gbo-num">Bonds</th><th scope="col" className="gbo-num">t a year</th></tr></thead>
        <tbody>{levels.map((l) => <tr key={l.level}><td>{LEVELS[l.level]}</td><td className="mono gbo-num">{l.bonds}</td><td className="mono gbo-num">{amountText(l.avoided)}</td></tr>)}</tbody>
      </table>
    </section>
  );
}

function Gaps({ project, chosen, states }: { project: Project; chosen: Chosen; states: Impact["by_state"] }) {
  const gaps = states.filter((s) => s.state !== "counted");
  if (gaps.length === 0) return null;
  return (
    <section aria-labelledby="gbi-gaps">
      <h2 id="gbi-gaps" className="aprj-sub">Why the other bonds have no CO₂ figure</h2>
      <table className="plain-table">
        <thead><tr><th scope="col">Reason</th><th scope="col" className="gbo-num">Bonds</th><th scope="col" className="gbo-num">Of portfolio</th></tr></thead>
        <tbody>
          {gaps.map((g) => (
            <tr key={g.state}>
              <td><a data-need={STATES[g.state].need} href={listHref(project, "results", at(chosen), { state: g.state })}>{STATES[g.state].name}</a><small className="muted gbo-under">{STATES[g.state].what}</small></td>
              <td className="mono gbo-num">{g.bonds}</td><td className="mono gbo-num">{shareText(g.share_of_volume)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p><a href={listHref(project, "results", at(chosen), { view: "reports" })}>Look for new reports</a></p>
    </section>
  );
}

/** How much of the avoided CO₂ has happened. */
function Stages({ lines }: { lines: NonNullable<Impact["stages"]> }) {
  if (lines.length === 0) return null;
  const all = lines.reduce((sum, s) => sum + s.amount, 0);
  return (
    <section className="gbi-environment" aria-labelledby="gbi-stages">
      <h2 id="gbi-stages" className="aprj-sub">Has the avoided CO₂ happened?</h2>
      <table className="plain-table">
        <thead><tr><th scope="col">Level</th><th scope="col" className="gbo-num">Bonds</th><th scope="col" className="gbo-num">t a year</th><th scope="col" className="gbo-num">Of the total</th></tr></thead>
        <tbody>
          {(Object.keys(STAGES) as Stage[]).map((stage) => {
            const own = lines.filter((s) => s.stage === stage);
            const amount = own.reduce((sum, s) => sum + s.amount, 0);
            return <tr key={stage}><td>{STAGES[stage].name}<small className="muted gbo-under">{STAGES[stage].what}</small></td><td className="mono gbo-num">{new Set(own.map((s) => s.security_id)).size}</td><td className="mono gbo-num">{amountText(amount)}</td><td className="mono gbo-num">{shareText(amount / all)}</td></tr>;
          })}
        </tbody>
      </table>
      <p className="muted">Avoided CO₂ is always calculated against what would have happened otherwise. The level says whether the quantity behind it is real. It never changes the total. A bond can have figures on several levels.</p>
      <details className="gbi-line"><summary>All {lines.length} figures with reason and page</summary><StageFigures lines={lines} bonds /></details>
    </section>
  );
}

/** Bonds that count although their report does not say that its figures are the financed part. */
function ShareNotStated({ project, chosen, bonds }: { project: Project; chosen: Chosen; bonds: Impact["bonds"] }) {
  const open = bonds.filter((b) => b.share_open).sort((a, b) => b.share_open! - a.share_open!);
  if (open.length === 0) return null;
  return (
    <details className="gbi-line">
      <summary>Financed part not stated: <span className="mono">{amountText(open.reduce((sum, b) => sum + b.share_open!, 0))}</span> t of the total, from {open.length} {open.length === 1 ? "bond" : "bonds"}</summary>
      <p className="muted">These reports do not say whether the avoided CO₂ is only the part the bonds paid for. ARP counts it as reported. If the reports mean whole projects, the true amount is lower.</p>
      <table className="plain-table">
        <thead><tr><th scope="col">Bond</th><th scope="col" className="gbo-num">t a year</th></tr></thead>
        <tbody>{open.map((b) => <tr key={b.security_id}><td><a href={listHref(project, "results", at(chosen), { bond: b.security_id })}>{b.name}</a></td><td className="mono gbo-num">{amountText(b.share_open!)}</td></tr>)}</tbody>
      </table>
    </details>
  );
}

/** What the money is for, and what the reports measure for other goals than CO₂. */
function EnvironmentalGoals({ impact }: { impact: Impact }) {
  const goals = impact.goals ?? [];
  const figures = impact.goal_figures ?? [];
  if (goals.length === 0) return null;
  return (
    <section className="gbi-environment" aria-labelledby="gbi-environment">
      <h2 id="gbi-environment" className="aprj-sub">Environmental goals</h2>
      <div className="gbi-two">
        <div>
          <table className="plain-table">
            <thead><tr><th scope="col">Goal</th><th scope="col" className="gbo-num">Of portfolio</th><th scope="col" className="gbo-num">Main goal of bonds</th></tr></thead>
            <tbody>{goals.map((g) => <tr key={g.goal}><td>{ENVIRONMENT[g.goal]}</td><td className="mono gbo-num">{g.share_of_volume < 0.0005 ? "< 0.1 %" : shareText(g.share_of_volume)}</td><td className="mono gbo-num">{g.main_goal_of}</td></tr>)}</tbody>
          </table>
          <p className="muted">What the report says comes first, else ICMA’s mapping of project categories. The main goal takes at least half of the allocated money.</p>
        </div>
        <div>
          {figures.length === 0 ? <p className="muted">No report gives a figure for another goal than CO₂ that can be shared out.</p> : <GoalLines figures={figures} />}
          <p className="muted">In proportion to the amount held, like CO₂. Never converted into CO₂ and never added to each other. “At most” means the report does not say which part the bond financed.</p>
        </div>
      </div>
    </section>
  );
}

type DerivedFigure = NonNullable<Impact["derived"]>[number];
const LINES: { kind: DerivedFigure["kind"]; name: string; what: string }[] = [
  { kind: "upper_limit", name: "Upper limit", what: "The report does not say which part of the projects the bonds financed, so the whole projects are taken. The true amount is lower or the same." },
  { kind: "enabled", name: "Enabled by grids", what: "Others avoid this CO₂: the wind and solar plants the grids connect. Never add it to the total, the plants may already count there." },
  { kind: "average", name: "Average over several years", what: "The report gives a sum for a period. ARP divided it by the years of that period." },
];

/** What the reports say beside the total: each kind on its own line, never in the result. */
function Derived({ figures }: { figures: DerivedFigure[] }) {
  if (figures.length === 0) return null;
  return (
    <section aria-labelledby="gbi-derived">
      <h2 id="gbi-derived" className="aprj-sub">Not in the total</h2>
      {LINES.map((line) => ({ ...line, own: figures.filter((f) => f.kind === line.kind).sort((a, b) => b.amount - a.amount) })).filter((line) => line.own.length > 0).map((line) => (
        <details key={line.kind} className="gbi-line">
          <summary>{line.name}: <span className="mono">{amountText(line.own.reduce((sum, f) => sum + f.amount, 0))}</span> t a year</summary>
          <p className="muted">{line.what}</p>
          <table className="plain-table">
            <thead><tr><th scope="col">Bond</th><th scope="col" className="gbo-num">In the report</th><th scope="col" className="gbo-num">t a year</th></tr></thead>
            <tbody>
              {line.own.map((f) => (
                <tr key={`${f.security_id}:${f.ref}`}>
                  <td>{f.bond}<small className="muted gbo-under">{f.label}, page {f.page}{f.years !== 1 && `. Divided by ${f.years} years`}{f.kind === "enabled" && !f.share_known && ". Financed part not stated, so an upper limit"}</small></td>
                  <td className="mono gbo-num">{amountText(f.stated)}</td><td className="mono gbo-num">{amountText(f.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      ))}
    </section>
  );
}

function SinceLast({ project, chosen, before }: { project: Project; chosen: Chosen; before: string }) {
  const { data } = useChanges(chosen.portfolio.portfolio_id, before, chosen.day);
  if (!data) return null;
  const count = (change: string) => data.groups.find((g) => g.change === change)?.bonds ?? 0;
  return (
    <p className="gbi-since">
      Since {dayMonth(before)}: <span className="mono">{count("new")}</span> new, <span className="mono">{count("gone")}</span> gone, <span className="mono">{count("changed")}</span> held in another amount, <span className="mono">{signed(data.avoided_after - data.avoided_before)}</span> t a year.{" "}
      <a href={listHref(project, "results", at(chosen), { view: "changes", before })}>See the changes</a>
    </p>
  );
}

function SaveResult({ chosen }: { chosen: Chosen }) {
  const queryClient = useQueryClient();
  const save = useMutation({ mutationFn: () => impactApi.save(chosen.portfolio.portfolio_id, chosen.day), onSuccess: () => queryClient.invalidateQueries({ queryKey: impactKey }) });
  return (
    <>
      <button type="button" className="btn-ghost" disabled={save.isPending} aria-busy={save.isPending} onClick={() => save.mutate()}><Icon name="Save" />Save result</button>
      {save.isSuccess && <span role="status" className="muted">Saved</span>}
      {save.isError && <span className="error-text" role="alert">{errorDetail(save.error)}</span>}
    </>
  );
}

function Result({ project, chosen }: { project: Project; chosen: Chosen }) {
  const { data, error } = useImpact(chosen.portfolio.portfolio_id, chosen.day);
  if (error) return <LoadError what="The result" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const avoided = data.totals.ghg_avoided!;
  const source = chosen.portfolio.dates.find((d) => d.as_of_date === chosen.day)?.source;
  return (
    <>
      <dl className="aprj-figures" aria-label="Key figures">
        <KeyFigure label="Avoided CO₂" value={`${amountText(avoided.amount)} t`}>a year. {avoided.amount > 0 && <a href={listHref(project, "results", at(chosen), { view: "calculation" })}>See the calculation</a>}</KeyFigure>
        <KeyFigure label="Per EUR 1 million" value={`${amountText(avoided.per_million)} t`}>a year, over the whole portfolio</KeyFigure>
        <KeyFigure label="Bonds with a figure" value={String(avoided.bonds)}>of {data.bonds.length} bonds</KeyFigure>
        <KeyFigure label="Covered" value={rangeText(avoided.covered_low, avoided.covered_high)}>of the portfolio</KeyFigure>
      </dl>
      <p className="muted">EUR {amountText(data.volume_eur / 1e6)} million, cash included. {source ? `${source}. ` : ""}Only figures the issuers report count: yearly, for this bond or a pool it belongs to, in proportion to the amount held.</p>
      {avoided.amount > 0 && (
        <p className="gbi-since">
          A person has confirmed <span className="mono">{amountText(avoided.confirmed)}</span> of <span className="mono">{amountText(avoided.amount)}</span> t on the page of the report.{" "}
          <a href={listHref(project, "results", at(chosen), { view: "check" })} data-need={avoided.confirmed < avoided.amount || undefined}>Check figures</a>
        </p>
      )}
      <Stages lines={data.stages ?? []} />
      <ShareNotStated project={project} chosen={chosen} bonds={data.bonds} />
      <ListChecks project={project} chosen={chosen} />
      {chosen.before && <SinceLast project={project} chosen={chosen} before={chosen.before} />}
      <div className="gbi-two">
        <Shares id="gbi-uses" title="Use of proceeds" parts={data.uses} volume={data.volume_eur} note="Share of the portfolio. Bonds whose report gives no split are left out." />
        <div className="gbi-stack">
          <Shares id="gbi-regions" title="Regions" parts={data.regions} volume={data.volume_eur} note="Share of the portfolio, by where the projects are." />
          <OtherMeasures totals={data.totals} />
        </div>
      </div>
      <div className="gbi-two">
        <Gaps project={project} chosen={chosen} states={data.by_state} />
        <div className="gbi-stack"><Levels levels={data.by_level} /><UnGoals chosen={chosen} all={data.bonds.length} /></div>
      </div>
      <EnvironmentalGoals impact={data} />
      <Derived figures={data.derived ?? []} />
    </>
  );
}

/** `#/argus/projects/green-bonds[?portfolio=&day=]`: what one portfolio's bonds achieve on one day. */
export function ImpactOverview({ project, portfolios, search }: { project: Project; portfolios: Portfolio[]; search: string }) {
  const chosen = useChosen(portfolios, search);
  const [adding, setAdding] = useState(false);
  const canEdit = useCanEdit();
  return (
    <div className="aprj-body">
      <div className="aprj-results-head">
        <ListPicker portfolios={portfolios} chosen={chosen} onChoose={(portfolio, day) => { window.location.hash = listHref(project, "", { portfolio, day }); }} />
        {canEdit && <div className="scr-actions"><SaveResult key={`${chosen.portfolio.portfolio_id} ${chosen.day}`} chosen={chosen} />{!adding && <button type="button" onClick={() => setAdding(true)}><Icon name="Add" />Add a list</button>}</div>}
      </div>
      {adding && <AddList project={project} portfolios={portfolios} onClose={() => setAdding(false)} />}
      <Result project={project} chosen={chosen} />
    </div>
  );
}
