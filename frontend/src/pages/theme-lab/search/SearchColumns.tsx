import type { Coverage } from "../coverage";
import "./search.css";
import { Fragment } from "react";
import { FunnelStrip } from "../funnel/FunnelStrip";
import type { RunPlan, RunSummary, ThemeCompanies } from "../../theme-builder/themeApi";
import type { ScopeChange, ScopeNow } from "../useScope";
import type { ThemeProfile } from "../profile-window/profileApi";
import type { ThemeValues } from "../values/valuesApi";
import { Preselection } from "./Preselection";
import { Reading } from "./Reading";
import { SEARCHES, STAGES, TEXTS, callsOf, companiesText, readableOf, type Numbers } from "./stages";
import type { Search } from "./ways";

const WIDTH = 280;

type Props = {
  list: ThemeCompanies; scope: ScopeNow; numbers: Numbers; coverage: Coverage[] | undefined; /** false until the reports have been counted: `numbers` then only knows the companies */ counted: boolean; plan: RunPlan | undefined; lastRun: RunSummary | undefined;
  disabled: boolean; noSearchWord: number | null; movedTo: Search | null; values: ThemeValues | undefined;
  onChoose: (search: Search) => void; onChange: (patch: ScopeChange) => void; onWords: () => void; onSchema: () => void; profile: ThemeProfile | undefined; onProfile: () => void;
};

const NAMES: Record<Search, string> = { narrow: "a narrow search", wide: "a wide search", every: "a search of every company" };

/** The wording of the numbers of stage 2, one line each; a count of 0 has no line, except the reports. */
function reportLines(n: Numbers): string[] {
  const has = (k: number, one: string, many: string) => `${k.toLocaleString("en-US")} ${k === 1 ? one : many}`;
  return [
    has(n.report, "has a report", "have a report"), n.ledger > 0 ? `${n.ledger.toLocaleString("en-US")} only in the Company Ledger` : "",
    n.neither > 0 ? has(n.neither, "has neither", "have neither") : "", n.fetchable > 0 ? `ARP looks for the report of ${n.fetchable.toLocaleString("en-US")} of them` : "",
  ].filter(Boolean);
}

/** Choose one of three searches: each column tells what the search does and shows the five stages with their dots. The chosen one holds the settings of stages 3 and 4. */
export function SearchColumns({ list, scope, numbers, coverage, counted, plan, lastRun, disabled, noSearchWord, movedTo, values, profile, onChoose, onChange, onWords, onSchema, onProfile }: Props) {
  const chosen: Search | null = scope.search_chosen ? list.search : null;
  const lastOfThis = lastRun && lastRun.search && lastRun.search === chosen ? lastRun : undefined;
  return (
    <section className="tl-searches" aria-label="Choose one of three searches">
      {SEARCHES.map((search) => {
        const text = TEXTS[search];
        const mine = chosen === search;
        const calls = mine ? callsOf(plan, readableOf(plan?.scopes.to_read ?? [], coverage)) : null;
        const withReport = numbers.report + numbers.ledger;
        return (
          <article key={search} className="tl-search" data-chosen={mine || undefined} aria-label={text.title}>
            <header>
              <h2>{text.title}</h2>
              {search === "wide" && <span className="tl-recommended">Recommended</span>}
            </header>
            <p>{text.does}</p>
            <p><strong>Use it when</strong> {text.use}</p>
            <p><strong>The catch</strong> {text.catch}</p>
            {mine ? <p className="tl-chosen" role="status">Chosen</p> : <button type="button" className="secondary" disabled={disabled} onClick={() => onChoose(search)}>Choose this search</button>}
            {mine && movedTo === search && <p className="tl-moved" role="status">These settings are now {NAMES[search]}.</p>}
            <ol className="tl-stages-list">
              {STAGES.map((name, k) => (
                <li key={name}>
                  <h3><span className="tl-stage-no">{k + 1}</span> {name}</h3>
                  {k === 0 && (
                    <>
                      <p className="tl-num">{companiesText(numbers.companies)}</p>
                      {counted && <FunnelStrip companies={numbers.companies} goOn={withReport} width={WIDTH} />}
                    </>
                  )}
                  {k === 1 && (
                    <>{(counted ? reportLines(numbers) : ["Counting the reports …"]).map((line) => <p key={line}>{line}</p>)}</>
                  )}
                  {k === 2 && (
                    <Fragment>
                      <p className="muted">{text.preselection}</p>
                      {counted && <FunnelStrip companies={numbers.report} goOn={Math.min(numbers.report, lastOfThis && mine ? lastOfThis.read : numbers.report)} total={numbers.companies} width={WIDTH} />}
                      {search !== "every" && !(lastOfThis && mine) && <p className="muted">How many of them go on is known after a run.</p>}
                      {mine
                        ? <Preselection list={list} scope={scope} disabled={disabled} noSearchWord={noSearchWord} onChange={onChange} onWords={onWords} />
                        : <p className="muted">{search === "narrow" ? "A company needs: search words." : search === "wide" ? "One hit is enough: search words, similar meaning, reported segments, supply chain." : "The model reads every report."}</p>}
                    </Fragment>
                  )}
                  {k === 3 && (mine
                    ? <Reading list={list} scope={scope} disabled={disabled} calls={calls} lastRun={lastOfThis} values={values} profile={profile} onChange={onChange} onSchema={onSchema} onProfile={onProfile} />
                    : <p className="muted">The model reads the passages of each report that are left and rates the company.</p>)}
                  {k === 4 && <p>Doubtful companies come to you, under Review.</p>}
                </li>
              ))}
            </ol>
          </article>
        );
      })}
    </section>
  );
}
