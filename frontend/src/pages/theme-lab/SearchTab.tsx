import { useState } from "react";
import { useIsMutating } from "@tanstack/react-query";
import { Icon } from "../../components/Icon";
import { PAGES, companiesHref, go, searchHref } from "../theme-builder/address";
import { Failure, Loading, Note, StepPage, useRights } from "../theme-builder/parts";
import { SaveBar, SavedSelects } from "../theme-builder/SavedSettings";
import { profileChanged } from "../theme-builder/settingsLogic";
import { applyFilters, loadProfile, refOf, settingsQueue, startRun, useCompanySources, useProfiles, useRatings, useRunPlan, useRuns, useThemeAction } from "../theme-builder/themeApi";
import { useCoverage } from "./coverage";
import { PRESETS, type Search } from "./search/ways";
import { SearchColumns } from "./search/SearchColumns";
import { StartRunDialog } from "./search/StartRunDialog";
import { keptIn, numbersOf } from "./search/stages";
import { WordsWindow } from "./search/WordsWindow";
import { ProfileWindow } from "./profile-window/ProfileWindow";
import { useThemeProfile } from "./profile-window/profileApi";
import { SchemaWindow } from "./SchemaWindow";
import { useValues } from "./values/valuesApi";
import type { TabProps } from "./tabs";
import { useScope, type ScopeChange } from "./useScope";
import { lastError } from "../../lib/storing";

const QUESTION = "How do we search?";

/** The tab Search: choose one of three searches, set stages 3 and 4 of it, and start the run. */
export function SearchTab({ theme }: TabProps) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const sources = useCompanySources();
  const ratings = useRatings(ref, theme.ratings.submission);
  const profiles = useProfiles();
  const [applied, setApplied] = useState(false);
  const [dialog, setDialog] = useState<"start" | "words" | "schema" | "profile" | null>(null);
  const [movedFrom, setMovedFrom] = useState<Search | null>(null);
  /** the search just chosen: the page marks it while it is being saved, which takes seconds for a long list */
  const [picking, setPicking] = useState<Search | null>(null);
  const { list, scope, change, choose } = useScope(theme, () => setApplied(false));
  const hasIndex = !!scope?.source_id;
  const coverage = useCoverage(ref, hasIndex);
  const plan = useRunPlan(ref, hasIndex);
  const runs = useRuns(ref, false);
  const values = useValues(ref);
  const profile = useThemeProfile(ref);
  const start = useThemeAction(({ ids, limit }: { ids: string[]; limit: number | null }) => startRun(ref, ids, undefined, limit), () => go(searchHref(ref, "run")));
  const apply = useThemeAction(() => applyFilters(ref), () => { setApplied(true); setDialog(null); });
  const undo = useThemeAction((name: string) => loadProfile(ref, name), () => setApplied(false), settingsQueue(ref));
  const running = theme.run_status === "running" || theme.run_status === "pending";
  const kept = keptIn(theme);
  const waiting = theme.ratings.state === "in_review";
  const disabled = !canEdit || running || waiting || !!kept;
  const saving = useIsMutating({ mutationKey: settingsQueue(ref).mutationKey }) > 0; // a setting, a profile, a study or a name
  const busy = saving || start.isPending || apply.isPending;
  const profileName = scope?.profile ?? "Standard";
  const changed = !!scope && profileChanged(scope, profiles.data?.find((p) => p.name === profileName));
  const noSearchWord = ratings.data?.length ? ratings.data.filter((r) => r.not_read === "no_search_word").length : null;
  const save = (patch: ScopeChange) => change({ ...patch, search_chosen: true });
  const toRead = plan.data?.scopes.to_read.length ?? 0;
  const applying = !!plan.data && toRead === 0 && !!list.data?.filters_changed;
  const choosePreset = (search: Search) => { setMovedFrom(null); setPicking(search); save(PRESETS[search]); };
  const settle = (patch: ScopeChange) => { setMovedFrom(list.data?.search ?? null); setPicking(null); save(patch); };
  const why = kept?.text ?? (waiting ? "The ratings wait for approval. A new run can start after that." : running ? "A run is going." : !scope?.search_chosen && hasIndex ? "Choose one of the three searches first." : "");
  const startOff = disabled || busy || !hasIndex || !plan.data || (!applying && (!scope?.search_chosen || plan.data.scopes.all.length === 0));
  return (
    <StepPage
      title={PAGES[2][1]} theme={theme} question={QUESTION} intro="Choose one of three searches. Each says how ARP finds the companies, how the model reads them and what that costs."
      actions={(
        <span className="tl-startrow">
          {why && <span className="muted">{why}</span>}
          {kept?.toChanges && <a className="button-link" href={searchHref(ref, "changes")}>Go to Changes</a>}
          <button type="button" disabled={startOff} aria-busy={busy} onClick={() => (applying ? apply.mutate() : setDialog("start"))}><Icon name={applying ? "Check" : "Start"} />{applying ? "Apply filters" : "Start run"}</button>
        </span>
      )}
    >
      <Failure of={list.error ?? sources.error ?? lastError(choose, start, apply, undo) ?? coverage.error ?? plan.error} />
      {applied && !applying && <Note tone="good">Filters applied. Result now shows the companies that pass.</Note>}
      {list.data && scope && (
        <>
          <div className="tl-bar">
            <SavedSelects theme={theme} scope={scope} disabled={disabled} onLoaded={() => setApplied(false)} />
            {changed && <span className="tl-undo"><button type="button" className="secondary" disabled={disabled || busy} onClick={() => undo.mutate(profileName)}>Undo changes</button></span>}
            <SaveBar theme={theme} scope={scope} disabled={disabled} />
          </div>
          {hasIndex
            ? <SearchColumns
                list={choose.isPending && picking ? { ...list.data, search: picking } : list.data} scope={scope} numbers={numbersOf(list.data, coverage.data)} coverage={coverage.data} counted={!!coverage.data} plan={plan.data} lastRun={runs.data?.[0]} disabled={disabled} noSearchWord={noSearchWord}
                movedTo={movedFrom !== null && movedFrom !== list.data.search ? list.data.search : null} values={values.data}
                onChoose={choosePreset} onChange={settle} onWords={() => setDialog("words")} onSchema={() => setDialog("schema")} profile={profile.data} onProfile={() => setDialog("profile")} />
            : <Note action={<a className="button-link secondary" href={companiesHref(ref)}>Go to Companies</a>}>Choose an index or portfolio to see its companies.</Note>}
        </>
      )}
      {list.isPending && <Loading />}
      {dialog === "start" && list.data && scope && plan.data && (
        <StartRunDialog
          list={list.data} scope={scope} plan={plan.data} coverage={coverage.data} ratings={ratings.data} disabled={!canEdit} pending={busy} error={start.error ?? apply.error}
          values={values.data} profile={profile.data} onChange={save} onStart={(ids, limit) => start.mutate({ ids, limit })} onApply={() => apply.mutate()} onClose={() => setDialog(null)} />
      )}
      {dialog === "words" && <WordsWindow theme={theme} onClose={() => setDialog(null)} />}
      {dialog === "schema" && <SchemaWindow theme={theme} onClose={() => setDialog(null)} onApproved={() => setDialog(null)} onProfile={() => setDialog("profile")} />}
      {dialog === "profile" && <ProfileWindow theme={theme} onClose={() => setDialog(null)} onSchema={() => setDialog("schema")} />}
    </StepPage>
  );
}
