import { useCallback, useDeferredValue, useEffect, useRef, useState } from "react";
import { PAGES, searchHref } from "../theme-builder/address";
import { Failure, Field, Loading, Note, SidePanel, StepPage, count, usePick, useRights } from "../theme-builder/parts";
import { HowLinked, RatingEvidence } from "../theme-builder/RatingEvidence";
import { EXPOSURE, TIERS, isUnclear, notRead, ratingCounts } from "../theme-builder/RatingCells";
import { RatingsList } from "../theme-builder/RatingsList";
import { ReadingPanel, whyUnclear } from "../theme-builder/ReadingView";
import { FindList, StagePanel, StopList, Way } from "../theme-builder/StageLists";
import { StagesPlaceholder, StagesSection } from "../theme-builder/StagesSection";
import { OUTCOME_NAMES, fieldsOf, toggled, type Choice } from "../theme-builder/stagesLogic";
import { correctRating, refOf, useRatings, useReading, useRunView, useStages, useThemeAction, type CompanyRating, type CompanyReading, type StageCompany, type ThemeState } from "../theme-builder/themeApi";
import { ThemeRisks } from "../../features/rd_lab/risks/ThemeRisks";
import { Icon } from "../../components/Icon";
import type { TabProps } from "./tabs";

const QUESTION = "Is the result right?";
const TITLE = PAGES[2][1];
type Tier = CompanyRating["rating"];
type Panel = { kind: "source" | "correct" | "stage"; id: string };
type Correction = { id: string; rating: Tier; reason: string; non_public: boolean };

/** The tab Result: the rating of every company is checked and corrected. Submitting, approving and sending the list are in the tab Delivery. */
export function ResultTab({ theme }: TabProps) {
  return <ApprovedTheme theme={theme} />;
}

const NoRun = ({ theme }: { theme: ThemeState }) => (
  <StepPage title={TITLE} theme={theme} question={QUESTION} intro="Here you see one rating per company once a run is finished.">
    <Note action={<a className="button-link" href={searchHref(refOf(theme), "search")}>Go to Search</a>}>There is no finished run yet.</Note>
  </StepPage>
);

function ApprovedTheme({ theme }: { theme: ThemeState }) {
  const ratings = useRatings(refOf(theme), theme.ratings.submission);
  const stages = useStages(refOf(theme));
  if (!ratings.data) return <StepPage title={TITLE} theme={theme} question={QUESTION}><Failure of={ratings.error} />{ratings.isPending && <Loading />}</StepPage>;
  const rows = ratings.data;
  // No rating at all, but a run that is over: the graphic still says where every company stopped. The page stays mounted while the stages load or fail: a new reader of a failed query asks again, and a page that came and went would loop.
  if (rows.length === 0 && (UNDERWAY.has(theme.run_status ?? "") || stages.data === null)) return <NoRun theme={theme} />;
  return <CheckRatings theme={theme} rows={rows} />;
}

const RUN_OPEN = new Set<string>(["pending", "running", "cancelled", "failed"]);
const UNDERWAY = new Set<string>(["pending", "running"]);

function introOf(theme: ThemeState, complete: boolean, noRatings: boolean) {
  const { state, sent_at } = theme.ratings;
  if (sent_at || state === "approved" || state === "in_review") return "The list is submitted or approved. You find it, its approval and the export in Delivery.";
  if (!complete && theme.ratings.unclear > 0) return "Some assignments are still open, so the list is not complete. Decide them before you submit the list in Delivery.";
  if (!complete) return "The run is not finished, so the list is not complete.";
  if (noRatings) return "Nobody has a rating yet.";
  return "Each company has a rating for how much it does in this theme. Open the source to check it and correct it if it is wrong. You submit the list in Delivery.";
}
type Show = "all" | "needs" | "exposed" | "excluded";
const inList = (r: CompanyRating) => r.decision !== "left_out";
/** A person decided that it belongs, but the run gave no rating: it needs a correction. */
const noRating = (r: CompanyRating) => r.decision === "belongs" && r.rating === "None";
const SHOWS: [Show, string, (r: CompanyRating) => boolean][] = [
  ["all", "All", inList], ["needs", "Needs me", (r) => r.decision === "open" || noRating(r) || isUnclear(r)], ["exposed", "Exposed", (r) => inList(r) && r.rating !== "None"], ["excluded", "Excluded", (r) => r.rating === "None" && !noRating(r)],
];

function CheckRatings({ theme, rows }: { theme: ThemeState; rows: CompanyRating[] }) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const { picked, pick, close } = usePick<Panel>();
  const run = useRunView(ref);
  const unclearRows = rows.filter((r) => inList(r) && isUnclear(r));
  const stages = useStages(ref);
  const [choice, setChoice] = useState<Choice | null>(null);
  const [find, setFind] = useState("");
  const [show, setShow] = useState<Show>("all");
  const [saved, setSaved] = useState<string | null>(null);
  const correct = useThemeAction(({ id, ...body }: Correction) => correctRating(ref, id, body), (_, c) => { setSaved(c.reason === UNDONE ? null : c.id); close(); });

  const { state, unclear } = theme.ratings;
  const listed = rows.filter(inList);
  const shown = rows.filter(SHOWS.find(([id]) => id === show)![2]);
  const unrated = listed.filter(noRating);
  const complete = !RUN_OPEN.has(theme.run_status ?? "") && unclear === 0;
  const editable = canEdit && (state === "draft" || state === "sent_back");
  const row = picked && "id" in picked ? rows.find((r) => r.company_id === picked.id) : undefined;
  const entries = stages.data?.companies ?? [];
  const entry = picked?.kind === "stage" ? entries.find((c) => c.company_id === picked.id) : undefined;
  const withFilters = entries.some((c) => c.stopped_at === "filters");
  const showStages = !UNDERWAY.has(theme.run_status ?? "") && stages.data !== null;
  const finder = showStages && entries.length > 10;
  const looked = useDeferredValue(find);
  const searching = finder && looked.trim() !== "";
  const details = (id: string) => pick({ kind: rows.some((r) => r.company_id === id) ? "source" : "stage", id });
  // The chart is a few thousand dots: it gets callbacks that never change, so a letter typed in the search field does not draw it again.
  const latest = useRef(details);
  useEffect(() => { latest.current = details; });
  const pickCompany = useCallback((id: string) => latest.current(id), []);
  const choose = useCallback((c: Choice, open?: boolean) => setChoice((now) => (open ? c : toggled(now, c))), []);
  const field = choice?.kind === "stage" ? fieldsOf(entries, !!stages.data?.list_stored).find((f) => f.stage === choice.stage) : undefined;
  const ofOutcome = choice?.kind === "outcome" ? new Set(entries.filter((c) => c.outcome === choice.outcome).map((c) => c.company_id)) : null;
  const noRatings = rows.length === 0;
  const just = rows.find((r) => r.company_id === saved && r.correction);
  const reading = useReading(ref, row);
  return (
    <StepPage title={TITLE} theme={theme} question={QUESTION} intro={noRatings && stages.data ? "Nobody has a rating. The graphic shows where each company stopped." : introOf(theme, complete, noRatings)} actions={editable && <a className="button-link secondary" href={searchHref(ref, "search")}><Icon name="Back" />Back</a>}>
      {!complete && editable && <Note tone={unclear > 0 ? "warn" : undefined} action={<a className="button-link secondary" href={searchHref(ref, "run")}>Go to the run</a>}>{unclear > 0 ? `${count(unclear, "assignment is", "assignments are")} still to decide.` : `${count(listed.length, "company has", "companies have")} a rating so far.`}</Note>}
      {unclearRows.length > 0 && (
        <Note tone="warn" action={editable && <button type="button" onClick={() => pick({ kind: "correct", id: unclearRows[0].company_id })}>Choose</button>}>
          {count(unclearRows.length, "company has", "companies have")} an unclear exposure. Choose it before you submit the ratings.
        </Note>
      )}
      {complete && editable && unrated.length > 0 && <Note tone="warn">{unrated.map((r) => r.name).join(", ")}: you decided that {unrated.length === 1 ? "it belongs" : "they belong"} to the theme, but the run gave no rating. Correct the rating before you submit.</Note>}
      {just?.correction && editable && (
        <Note action={<button type="button" className="secondary" disabled={correct.isPending} aria-busy={correct.isPending} onClick={() => correct.mutate({ id: just.company_id, rating: just.correction!.before, reason: UNDONE, non_public: false })}><Icon name="Undo" />Undo</button>}>
          Saved: {just.name} is now {EXPOSURE[just.rating]}, before it was {EXPOSURE[just.correction.before]}. The reason is kept.
        </Note>
      )}
      {theme.open_review && <p className="muted"><span>Part of the review "{theme.open_review.name}".</span> <a href={searchHref(ref, "changes")}>See the changes</a></p>}
      {!noRatings && <p className="muted">{ratingCounts(rows)}</p>}
      {showStages && (stages.data
        ? <StagesSection theme={theme} stages={stages.data} run={run.data} choice={choice} picked={picked && "id" in picked ? picked.id : undefined} onChoose={choose} onPick={pickCompany} />
        : <StagesPlaceholder error={stages.error} />)}
      {finder && <input type="search" className="tb-find" aria-label="Find any company of the run" placeholder="Find any company of the run" value={find} onChange={(e) => setFind(e.target.value)} />}
      {searching ? <FindList companies={entries} text={looked} selected={picked && "id" in picked ? picked.id : undefined} onDetails={details} />
        : field ? <StopList theme={theme} field={field} selected={picked && "id" in picked ? picked.id : undefined} onDetails={details} onShowAll={noRatings ? undefined : () => setChoice(null)} search={!finder} />
        : !noRatings && <RatingsList
          rows={ofOutcome ? rows.filter((r) => ofOutcome.has(r.company_id)) : shown} of={rows.length} search={!finder} links={rows.some((r) => r.links != null)} selected={row} canCorrect={(r) => editable && inList(r)}
          onSource={(r) => pick({ kind: "source", id: r.company_id })} onCorrect={(r) => pick({ kind: "correct", id: r.company_id })}
          head={choice?.kind === "outcome"
            ? <div className="tb-actions"><h3>{OUTCOME_NAMES[choice.outcome]}: {ofOutcome!.size}</h3><button type="button" className="secondary" onClick={() => setChoice(null)}>Show all ratings</button></div>
            : <div className="seg" role="group" aria-label="Which companies">
              {SHOWS.map(([id, label, fits]) => <button key={id} type="button" aria-pressed={show === id} onClick={() => setShow(id)}>{label} {rows.filter(fits).length}</button>)}
            </div>}
        />}
      <ThemeRisks taxonomyId={ref.taxonomyId} />
      {entry && <StagePanel company={entry} withFilters={withFilters} onClose={close} />}
      {row && picked?.kind === "source" && <SourcePanel row={row} way={entries.find((c) => c.company_id === row.company_id)} withFilters={withFilters} reading={reading} onCorrect={editable && inList(row) ? () => pick({ kind: "correct", id: row.company_id }) : undefined} onClose={close} />}
      {row && picked?.kind === "correct" && <CorrectPanel key={row.company_id} row={row} reading={reading.data} busy={correct.isPending} error={correct.error} onSave={(c) => correct.mutate({ id: row.company_id, ...c })} onClose={close} />}
    </StepPage>
  );
}

const UNDONE = "Correction undone";

type ReadingState = ReturnType<typeof useReading>;

function SourcePanel({ row, way, withFilters, reading, onCorrect, onClose }: { row: CompanyRating; way?: StageCompany; withFilters: boolean; reading: ReadingState; onCorrect?: () => void; onClose: () => void }) {
  const exposure = (
    <>
      <p>{!notRead(row) && `Confidence ${Math.round(row.confidence * 100)}%. `}Activity: {row.activity}.</p>
      <RatingEvidence rating={row} reason={notRead(row) ? "What ARP did" : "Why ARP rated it so"} />
      <HowLinked rating={row} />
    </>
  );
  return (
    <SidePanel title={row.name} onClose={onClose}>
      {way && <Way company={way} withFilters={withFilters} />}
      {row.risks == null ? (
        <>
          <h3>{notRead(row) ?? `Exposure: ${EXPOSURE[row.rating]}`}</h3>
          {row.correction && <p>Corrected by {row.correction.by}: from {EXPOSURE[row.correction.before]} to {EXPOSURE[row.rating]}. Reason: “{row.correction.reason}”</p>}
          {exposure}
        </>
      ) : <ReadingPanel row={row} reading={reading.data} error={reading.error} exposure={exposure} />}
      {onCorrect && <div className="tb-actions"><button type="button" className="secondary" onClick={onCorrect}><Icon name="Edit" />Correct rating</button></div>}
    </SidePanel>
  );
}

/** Correct the exposure of a company; for an unclear one nothing is chosen at the start, and the reason and the sum are at hand. */
function CorrectPanel({ row, reading, busy, error, onSave, onClose }: { row: CompanyRating; reading: CompanyReading | null | undefined; busy: boolean; error: unknown; onSave: (c: Omit<Correction, "id">) => void; onClose: () => void }) {
  const unclear = isUnclear(row);
  const [rating, setRating] = useState<Tier | "">(unclear ? "" : row.rating);
  const [reason, setReason] = useState("");
  const [nonPublic, setNonPublic] = useState(row.correction?.non_public ?? false);
  return (
    <SidePanel title={unclear ? `Choose the exposure of ${row.name}` : `Correct ${row.name}`} onClose={onClose}>
      {unclear && <p>{row.risks == null ? row.rationale : whyUnclear(row)}</p>}
      <Field label="New exposure">
        <select value={rating} onChange={(e) => setRating(e.target.value as Tier | "")}>
          {unclear && <option value="" disabled>Choose a level</option>}
          {TIERS.map((t) => <option key={t} value={t}>{EXPOSURE[t]}</option>)}
        </select>
      </Field>
      <Field label="Why?"><textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} /></Field>
      <label className="tb-check"><input type="checkbox" checked={nonPublic} onChange={(e) => setNonPublic(e.target.checked)} />This rests on non-public information. Leave it out of public exports.</label>
      <Failure of={error} />
      <div className="tb-actions">
        <button type="button" disabled={busy || !rating || rating === row.rating || !reason.trim()} aria-busy={busy} onClick={() => rating && onSave({ rating, reason: reason.trim(), non_public: nonPublic })}><Icon name="Save" />Save correction</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
      {unclear && reading && <><h3>The calculation</h3><p>{reading.calculation}</p><h3>What the check says</h3><p>{reading.share_note}</p></>}
    </SidePanel>
  );
}
