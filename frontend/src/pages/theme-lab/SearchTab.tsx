import { useState } from "react";
import { Icon } from "../../components/Icon";
import { PAGES, companiesHref, go, searchHref } from "../theme-builder/address";
import { Failure, Loading, Note, StepPage, count, useRights } from "../theme-builder/parts";
import { SaveBar, SavedSelects } from "../theme-builder/SavedSettings";
import { SettingsTable } from "../theme-builder/SettingsTable";
import { applyFilters, refOf, startRun, useCompanySources, useRatings, useThemeAction, type ThemeCompanies } from "../theme-builder/themeApi";
import type { TabProps } from "./tabs";
import { useScope } from "./useScope";

const QUESTION = "How do we search?";
type Row = ThemeCompanies["rows"][number];

/** What the start of a run will do with the list, in one sentence. */
function summary(list: ThemeCompanies): string {
  const of = (action: Row["action"]) => list.rows.filter((r) => r.action === action).length;
  const [read, there, missing] = [of("read"), of("has_result"), of("missing")];
  const parts = [`${read} will be read`, there && `${count(there, "has", "have")} a result`, missing && `${count(missing, "has no filing and is", "have no filing and are")} left out`].filter(Boolean);
  const passed = list.rows.length === list.total ? "" : `, ${count(list.rows.length, "passes", "pass")} the filters`;
  return `${count(list.total, "company", "companies")} in the list${passed}: ${parts.join(", ")}.`;
}

/** Each company to read costs one call for each of the three reading steps of an activity, two more with the company reading and one with the type of link. */
const modelCalls = (list: ThemeCompanies, toRead: number): number => toRead * (list.activities * 3 + (list.scope.company_reading ? 2 : 0) + (list.scope.link_types ? 1 : 0));

/** The tab Search: how ARP searches, reads and rates the companies of the list, and the start of the run. */
export function SearchTab({ theme }: TabProps) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const sources = useCompanySources();
  const ratings = useRatings(ref, theme.ratings.submission);
  const [applied, setApplied] = useState(false);
  const { list, scope, change, choose } = useScope(theme, () => setApplied(false));
  const start = useThemeAction((ids: string[]) => startRun(ref, ids), () => go(searchHref(ref, "run")));
  const apply = useThemeAction(() => applyFilters(ref), () => setApplied(true));
  const toRead = (list.data?.rows ?? []).filter((r) => r.action === "read").map((r) => r.company_id);
  const locked = theme.ratings.state === "in_review";
  const applying = toRead.length === 0 && !!list.data?.filters_changed;
  const busy = choose.isPending || start.isPending || apply.isPending;
  const noSearchWord = ratings.data?.length ? ratings.data.filter((r) => r.not_read === "no_search_word").length : null;
  const calls = list.data ? modelCalls(list.data, toRead.length) : 0;
  return (
    <StepPage
      title={PAGES[2][1]} theme={theme} question={QUESTION} intro="Say how ARP searches the reports, reads them and rates the companies, then start the run."
      actions={
        applying
          ? <button type="button" disabled={!canEdit || locked || busy} aria-busy={apply.isPending} onClick={() => apply.mutate()}><Icon name="Check" />Apply filters</button>
          : <button type="button" disabled={!canEdit || locked || toRead.length === 0 || busy} aria-busy={choose.isPending || start.isPending} onClick={() => start.mutate(toRead)}><Icon name="Start" />Start run</button>
      }
    >
      <Failure of={list.error ?? sources.error ?? choose.error ?? start.error ?? apply.error} />
      {locked && <Note tone="warn">The ratings wait for approval. A new run can start after that.</Note>}
      {applied && !applying && <Note tone="good">Filters applied. Result now shows the companies that pass.</Note>}
      {list.data && scope && (
        <>
          <SavedSelects theme={theme} scope={scope} disabled={!canEdit} busy={busy} onLoaded={() => setApplied(false)} />
          <SettingsTable part="search" key={`${scope.profile}|${scope.study}`} list={list.data} scope={scope} sources={sources.data ?? []} disabled={!canEdit} noSearchWord={noSearchWord} ratings={ratings.data} onChange={change} />
          <SaveBar theme={theme} scope={scope} disabled={!canEdit} />
        </>
      )}
      {list.isPending && <Loading />}
      {list.data && !scope?.source_id && <Note action={<a className="button-link" href={companiesHref(ref)}>Go to Companies</a>}>Choose an index or portfolio to see its companies.</Note>}
      {list.data && scope?.source_id && (
        <Note>
          <span>{summary(list.data)}</span> <span>Up to {calls.toLocaleString("en-US")} model {calls === 1 ? "call" : "calls"}.</span>
          {scope.links && !scope.link_types && <> <span>The next run does not read the type of link, so new companies count as the theme says.</span></>}
        </Note>
      )}
    </StepPage>
  );
}
