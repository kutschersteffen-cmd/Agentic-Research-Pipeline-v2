import "./themeLab.css";
import { useState } from "react";
import { useConfirm } from "../../lib/useConfirm";
import { Failure, Field, Loading, Note, SidePanel, StepPage, count, usePick, useRights } from "../theme-builder/parts";
import { SourceOriginal } from "../theme-builder/RatingEvidence";
import { refOf, useThemeAction, type ThemeState } from "../theme-builder/themeApi";
import { ChangesTable } from "./ChangesTable";
import { ReviewNumbers } from "./ReviewNumbers";
import { StartReviewForm } from "./StartReviewForm";
import { PAGES, searchHref } from "../theme-builder/address";
import { cancelReview, changeReview, decideReview, useReview, useReviews, type Answer, type LeaveRule, type ReviewChange, type ReviewView } from "./reviewApi";
import { CHANGE_WORDS, LEAVE_RULES, causeText, day, decisions, levelText, openChanges, suggestions, toReadText, undecided } from "./reviewWords";
import { lastError } from "../../lib/storing";
import { DayField } from "../../components/DayField";
import { GAP } from "../../lib/gap";

/** Changes since last quarter: the new ratings against the last approved list, and the analyst decides every change. */
export function ChangesTab({ theme }: { theme: ThemeState }) {
  return <StepPage title={PAGES[2][1]} theme={theme} question="What changed since the last list?"><Changes theme={theme} /></StepPage>;
}

function Changes({ theme }: { theme: ThemeState }) {
  const { open_review: open } = theme;
  if (theme.reviews === "none") return <Note>There is no approved list to compare with yet. It starts with the second delivery.</Note>;
  if (open && open.version !== theme.version) {
    return <p>The review “{open.name}” works on version {open.version}. <a href={searchHref({ taxonomyId: theme.taxonomy_id, version: open.version }, "changes")}>Open it</a></p>;
  }
  return open ? <OpenReview theme={theme} reviewId={open.review_id} /> : <Between theme={theme} />;
}

/** No review is open: the newest approved one is shown as it was, and the form starts the next. */
function Between({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const reviews = useReviews(ref);
  const approved = (reviews.data ?? []).filter((r) => r.state === "approved" && r.version === theme.version);
  const [chosen, setChosen] = useState<string>();
  const [starting, setStarting] = useState(false);
  const { canEdit } = useRights();
  const shown = approved.find((r) => r.review_id === chosen) ?? approved[0];
  const review = useReview(ref, shown?.review_id);
  if (reviews.isPending) return <Loading />;
  if (!shown) return canEdit ? <StartReviewForm theme={theme} /> : <p>No review has been done yet.</p>;
  return (
    <>
      <div className="tb-actions">
        {approved.length > 1 && (
          <Field label="Review"><select value={shown.review_id} onChange={(e) => setChosen(e.target.value)}>{approved.map((r) => <option key={r.review_id} value={r.review_id}>{r.name}</option>)}</select></Field>
        )}
        {canEdit && !starting && <button type="button" onClick={() => setStarting(true)}>Start next review</button>}
      </div>
      {starting && <StartReviewForm theme={theme} />}
      <Failure of={reviews.error ?? review.error} />
      {review.data ? <ReviewBody theme={theme} review={review.data} /> : <Loading />}
    </>
  );
}

function OpenReview({ theme, reviewId }: { theme: ThemeState; reviewId: string }) {
  const review = useReview(refOf(theme), reviewId);
  return review.data ? <ReviewBody theme={theme} review={review.data} /> : <><Failure of={review.error} />{review.isPending && <Loading />}</>;
}

/** A review with its head, its notes and its changes. Only an open one that nobody has submitted can be changed. */
function ReviewBody({ theme, review }: { theme: ThemeState; review: ReviewView }) {
  const ref = refOf(theme);
  const { canEdit } = useRights();
  const { picked, pick, close } = usePick<string>();
  const { ask, dialog } = useConfirm();
  const decide = useThemeAction((answers: Record<string, Answer | null>) => decideReview(ref, review.review_id, answers));
  const cancel = useThemeAction(() => cancelReview(ref, review.review_id));
  const live = review.state === "open";
  const editable = live && canEdit && theme.ratings.state !== "in_review" && theme.ratings.state !== "approved";
  const { summary } = review;
  const todo = openChanges(review);
  const open = live ? undecided(review.changes) : [];
  const change = review.changes.find((c) => c.company_id === picked);
  return (
    <div className="tl-review">
      <header className="tl-head">
        <h2>{review.name}</h2>
        <p className="muted">Compared with the list of {day(review.base.approved_at)}{GAP}{STATE[review.state]}</p>
        {live && canEdit && <button type="button" className="secondary" disabled={cancel.isPending || theme.ratings.state === "in_review"} onClick={() => ask(CANCEL, () => cancel.mutate(undefined))}>Cancel review</button>}
      </header>
      {dialog}
      <Failure of={lastError(decide, cancel)} />
      {live && todo > 0 && (
        <Note tone="warn" action={editable && <button type="button" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate(suggestions(review.changes))}>Accept suggestions</button>}>
          {decisions(open.length)}
        </Note>
      )}
      {live && summary.waiting > 0 && (
        <Note tone="warn" action={<a className="button-link secondary" href={searchHref(ref, "review")}>Go to Review</a>}>{count(summary.waiting, "company needs", "companies need")} a rating first.</Note>
      )}
      <Settings theme={theme} review={review} editable={editable} />
      {summary.to_read && (
        <p className="tl-read">{toReadText(summary.to_read)} {live && summary.to_read.new_filings + summary.to_read.new_companies + summary.to_read.again > 0 && <a className="button-link secondary" href={searchHref(ref, "search")}>Go to Search</a>}</p>
      )}
      <h3>What changes in the list</h3>
      <ReviewNumbers summary={summary} />
      <h3>Changes {review.changes.length}</h3>
      {review.changes.length === 0
        ? <p className="muted">Nothing changes in the list.</p>
        : <ChangesTable changes={review.changes} busy={decide.isPending} onDecide={editable ? (id, answer) => decide.mutate({ [id]: answer }) : undefined} onOpen={(c) => pick(c.company_id)} />}
      {change && <ChangePanel change={change} onClose={close} />}
    </div>
  );
}

const STATE: Record<ReviewView["state"], string> = { open: "Open", approved: "Approved", cancelled: "Cancelled" };
const CANCEL = { title: "Cancel this review?", text: "The approved list counts again, and your decisions here are lost.", yes: "Cancel review", no: "Keep the review" };

/** The cut-off, the delivery date and when a member leaves: a day is saved when its field is left, the choice as soon as it changes. */
function Settings({ theme, review, editable }: { theme: ThemeState; review: ReviewView; editable: boolean }) {
  const save = useThemeAction((body: { cut_off?: string | null; due?: string | null; leave_rule?: LeaveRule }) => changeReview(refOf(theme), review.review_id, body));
  if (!editable) {
    const rule = LEAVE_RULES.find(([id]) => id === review.leave_rule)![1];
    return <p className="muted">Reports published until {day(review.cut_off)}{GAP}Delivery {day(review.due)}{GAP}A member leaves: {rule.charAt(0).toLowerCase()}{rule.slice(1)}</p>;
  }
  return (
    <div className="tb-fields tl-settings">
      <Field label="Reports published until"><DayField value={review.cut_off ?? ""} onSave={(day) => save.mutate({ cut_off: day || null })} /></Field>
      <Field label="Delivery"><DayField value={review.due ?? ""} onSave={(day) => save.mutate({ due: day || null })} /></Field>
      <Field label="A member leaves">
        <select value={review.leave_rule} onChange={(e) => save.mutate({ leave_rule: e.target.value as LeaveRule })}>{LEAVE_RULES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
      </Field>
      <Failure of={save.error} />
    </div>
  );
}

function ChangePanel({ change, onClose }: { change: ReviewChange; onClose: () => void }) {
  return (
    <SidePanel title={change.name} onClose={onClose}>
      <p>{CHANGE_WORDS[change.change]}: {levelText(change.before)} to {levelText(change.after)}. {causeText(change)}.</p>
      <h3>Why</h3>
      <p>{change.reason}</p>
      {change.source && <><h3>What the filing says</h3><SourceOriginal source={change.source} /></>}
    </SidePanel>
  );
}
