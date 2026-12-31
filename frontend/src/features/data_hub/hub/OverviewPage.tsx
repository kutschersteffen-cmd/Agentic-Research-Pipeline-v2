import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { WorkButton } from "../../../components/WorkButton";
import { useListSearch } from "../../../lib/useListSearch";
import { useHubAccess } from "../release/access";
import { refusalOf, useStep } from "../release/api";
import { dayText } from "../release/format";
import { Section } from "../release/parts";
import { useChecks } from "../checks/useChecks";
import { errorDetail, entriesBreak } from "../checks/text";
import type { ChecksState } from "../checks/api";
import { reopenPoint, type Overview, type Point } from "./api";
import { HowCurrent } from "./HowCurrent";
import { feedHref, isCurrent, isEmpty, wayOf, wizardHref } from "./hubText";
import { NextStep, NoRole, WithOverview } from "./parts";
import { PointPanel } from "./PointPanel";
import { Icon } from "../../../components/Icon";

/** `#/dataHub` (spec data-hub, decision 38): what to do next, how current the data is, and every open point with its decision. `?point=` opens one. */
export function OverviewPage() {
  return <WithOverview title="Overview">{(overview) => <Content overview={overview} />}</WithOverview>;
}

function Content({ overview }: { overview: Overview }) {
  const { mayPrepare } = useHubAccess();
  const [openId, setOpenId] = useState(useSearchParams()[0].get("point"));
  const open = overview.points.find((p) => p.point_id === openId);
  const checks = useChecks().query.data;
  const errors = checks?.errors ?? 0;
  const reader = !mayPrepare && <NoRole />;
  if (isEmpty(overview)) return <>{reader}<FirstLoads mayPrepare={mayPrepare} /></>;
  const current = isCurrent(overview);
  return (
    <>
      {reader}
      <NextStep overview={overview} mayPrepare={mayPrepare} errors={errors} />
      {overview.new && <Steps steps={overview.steps} />}
      <HowCurrent feeds={overview.feeds} />
      {(!current || errors > 0) && <OpenPoints overview={overview} checks={errors > 0 ? checks : undefined} openId={openId} onOpen={setOpenId} mayPrepare={mayPrepare} />}
      {overview.accepted.length > 0 && <Accepted points={overview.accepted} mayPrepare={mayPrepare} />}
      {current && overview.coming_up.length > 0 && <ComingUp rows={overview.coming_up} />}
      {open && <PointPanel key={open.point_id} point={open} asOf={overview.new?.as_of} mayPrepare={mayPrepare} onClose={() => setOpenId(null)} />}
    </>
  );
}

const FIRST: { feed: "security_master" | "holdings" | "esg"; name: string; what: string; why: string }[] = [
  { feed: "security_master", name: "Security Master", what: "Which security belongs to which company", why: "Without it holdings cannot be matched." },
  { feed: "holdings", name: "Holdings", what: "What each portfolio holds", why: "One file per portfolio, or one for all." },
  { feed: "esg", name: "ESG data", what: "Values per company", why: "One file per month." },
];

function FirstLoads({ mayPrepare }: { mayPrepare: boolean }) {
  return (
    <Section title="Start with three files">
      <ol className="dh-first">
        {FIRST.map(({ feed, name, what, why }, i) => (
          <li key={feed}>
            <div><h3>{name}</h3><p>{what}. {why}</p></div>
            {mayPrepare && <a className={`button-link ${i ? "secondary" : "btn-primary"}`} href={wizardHref(feed)} aria-label={`Load file: ${name}`}><Icon name="Upload" />Load file</a>}
          </li>
        ))}
      </ol>
      <p className="muted">Index weights and news can follow later.</p>
    </Section>
  );
}

const STEPS: [keyof Overview["steps"], string][] = [["load", "Load"], ["match", "Match"], ["check", "Check"], ["release", "Release"]];

function Steps({ steps }: { steps: Overview["steps"] }) {
  return (
    <ol className="dh-steps" aria-label="Steps to the release">
      {STEPS.map(([id, name]) => (
        <li key={id} data-status={steps[id].status} aria-current={steps[id].status === "now" ? "step" : undefined}>
          <b>{name}</b><span className="visually-hidden">{steps[id].status}</span><span>{steps[id].text}</span>
        </li>
      ))}
    </ol>
  );
}

const EFFECT: Record<Point["effect"], string> = { stops: "Stops release", decide: "To decide" };
type Shown = "all" | Point["effect"];

/** The entries that break a rule of Data Checks stand in the list as one point, the first. */
type Row = Point | ChecksState;
const isChecks = (row: Row): row is ChecksState => "errors" in row;

function OpenPoints({ overview, checks, openId, onOpen, mayPrepare }: { overview: Overview; checks?: ChecksState; openId: string | null; onOpen: (id: string | null) => void; mayPrepare: boolean }) {
  const { points, feeds, new: state } = overview;
  const [effect, setEffect] = useState<Shown>("all");
  const rows: Row[] = [...(checks ? [checks] : []), ...points];
  const effectOf = (r: Row): Point["effect"] => (isChecks(r) ? "decide" : r.effect);
  const ofEffect = rows.filter((r) => effect === "all" || effectOf(r) === effect);
  const words = (r: Row) => (isChecks(r) ? `${entriesBreak(r.errors)} ${errorDetail(r)} Data Checks` : `${r.title} ${r.detail}`);
  const { shown, search } = useListSearch(ofEffect, words, "Search points");
  const count = (e: Shown) => rows.filter((r) => e === "all" || effectOf(r) === e).length;
  const from = (p: Point) => feeds.find((f) => f.feed === p.feed)?.name ?? p.feed;
  if (rows.length === 0) return <Section title="Open points"><p className="muted">No open points.</p></Section>;
  return (
    <Section title="Open points" aside={(
      <fieldset className="seg co-scope">
        <legend className="visually-hidden">Which points</legend>
        {(["all", "stops", "decide"] as const).map((e) => (
          <label key={e}><input type="radio" name="dh-effect" checked={effect === e} onChange={() => setEffect(e)} />{e === "all" ? "All" : EFFECT[e]} <span className="muted">{count(e)}</span></label>
        ))}
      </fieldset>
    )}>
      {search}
      <div className="scroll-box dh-points-box" role="region" aria-label="Open points, table" tabIndex={0}>
        <table className="co-table dh-table dh-points">
          <caption className="visually-hidden">Open points</caption>
          <thead><tr><th scope="col">Point</th><th scope="col">From</th><th scope="col">What it does</th><th scope="col"><span className="visually-hidden">Next step</span></th></tr></thead>
          <tbody>
            {shown.map((p) => {
              if (isChecks(p)) return <ChecksRow key="data-checks" state={p} />;
              const way = mayPrepare && wayOf(p, state?.as_of);
              return (
                <tr key={p.point_id} aria-selected={p.point_id === openId} onClick={(e) => { if (!(e.target as HTMLElement).closest("a, button")) onOpen(p.point_id); }}>
                  <td><button type="button" className="link-button" onClick={() => onOpen(p.point_id)}>{p.title}</button>{p.detail && <small>{p.detail}</small>}</td>
                  <td data-head="From">{from(p)}</td>
                  <td data-head="What it does"><span className="dh-status" data-tone={p.effect === "stops" ? "person" : undefined}>{EFFECT[p.effect]}</span></td>
                  <td>{way ? <a className="button-link secondary" href={way.href}>{way.label}</a> : <button type="button" onClick={() => onOpen(p.point_id)} aria-label={`Look: ${p.title}`}>Look</button>}</td>
                </tr>
              );
            })}
            {shown.length === 0 && !search && <tr data-still=""><td colSpan={4} className="muted">None.</td></tr>}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function ChecksRow({ state }: { state: ChecksState }) {
  const title = entriesBreak(state.errors);
  return (
    <tr data-still="">
      <td><a href="#/checks">{title}</a><small>{errorDetail(state)}</small></td>
      <td data-head="From">Data Checks</td>
      <td data-head="What it does"><span className="dh-status">{EFFECT.decide}</span></td>
      <td><a className="button-link secondary" href="#/checks" aria-label={`Look: ${title}`}>Look</a></td>
    </tr>
  );
}

const validText = (p: Overview["accepted"][number]) => (p.valid === "state" ? "This state" : p.limit_pct ? `Up to ${p.limit_pct} % off` : "Until the next ESG file");

function Accepted({ points, mayPrepare }: { points: Overview["accepted"]; mayPrepare: boolean }) {
  const reopen = useStep(reopenPoint);
  const { shown, search } = useListSearch(points, (p) => `${p.title} ${p.reason} ${p.by}`, "Search accepted points");
  return (
    <Section title="Accepted for this state">
      {reopen.isError && <p className="error-text" role="alert">{refusalOf(reopen.error)}</p>}
      {search}
      <div className="scroll-box dh-points-box" role="region" aria-label="Accepted for this state, table" tabIndex={0}>
        <table className="co-table dh-table">
          <caption className="visually-hidden">Accepted for this state</caption>
          <thead><tr><th scope="col">Point</th><th scope="col">Reason</th><th scope="col">Valid for</th><th scope="col">By</th><th scope="col"><span className="visually-hidden">Undo</span></th></tr></thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.point_id} data-still="">
                <td>{p.title}</td><td data-head="Reason">{p.reason}</td><td data-head="Valid for">{validText(p)}</td><td data-head="By">{p.by}, {dayText(p.at)}</td>
                <td>{mayPrepare && <WorkButton disabled={reopen.isPending} aria-label={`Reopen: ${p.title}`} onClick={() => reopen.mutateAsync(p.point_id).catch(() => undefined)}>Reopen</WorkButton>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

const ComingUp = ({ rows }: { rows: Overview["coming_up"] }) => (
  <Section title="Coming up">
    <ul className="wb-lines">{rows.map((r) => <li key={r.feed}><a href={feedHref(r.feed)}>{r.title}</a></li>)}</ul>
  </Section>
);
