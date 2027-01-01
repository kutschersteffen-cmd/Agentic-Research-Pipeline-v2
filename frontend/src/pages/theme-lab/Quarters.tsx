import { useState } from "react";
import { Failure, ListWindow, Loading } from "../theme-builder/parts";
import { EXPOSURE } from "../theme-builder/RatingCells";
import { linkNames } from "../theme-builder/linkTypes";
import { refOf, useRatings, type CompanyRating, type ThemeState } from "../theme-builder/themeApi";
import { useFirstLists, useReview, useReviews, type ReviewMember, type ReviewRow } from "./reviewApi";
import { MEMBER_STATUS, day, listState, memberLevel } from "./reviewWords";

type Shown = { kind: "list" } | { kind: "review"; row: ReviewRow } | { kind: "first"; version: number };
const reviewState = (row: ReviewRow, theme: ThemeState) =>
  row.state === "approved" ? "Approved" : row.state === "cancelled" ? "Cancelled" : row.version === theme.version && theme.ratings.state === "in_review" ? "Waits for approval" : "Open";

/** One row per review, newest first; a theme without a review has one row, "This list". */
export function Quarters({ theme }: { theme: ThemeState }) {
  const reviews = useReviews(refOf(theme));
  const firsts = useFirstLists(refOf(theme));
  const [shown, setShown] = useState<Shown | null>(null);
  if (reviews.isPending) return <Loading />;
  const rows = reviews.data ?? [];
  const open = (s: Shown) => setShown((now) => (now && JSON.stringify(now) === JSON.stringify(s) ? null : s));
  return (
    <section className="tl-quarters">
      <h2>Quarters</h2>
      <Failure of={reviews.error} />
      <table className="tb-table phone-rows" aria-label="Quarters">
        <thead><tr><th>Quarter</th><th>Delivery</th><th>Status</th><th>Companies</th><th className="tb-w-actions"><span className="visually-hidden">List</span></th></tr></thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td data-name>This list</td><td data-label="Delivery">–</td><td data-label="Status">{listState(theme)}</td><td data-label="Companies">{theme.ratings.rated}</td>
              <td data-do><button type="button" className="secondary" aria-pressed={shown?.kind === "list"} onClick={() => open({ kind: "list" })}>See list</button></td>
            </tr>
          )}
          {rows.map((r) => (
            <tr key={r.review_id}>
              <td data-name>{r.name}</td><td data-label="Delivery">{day(r.due)}</td><td data-label="Status">{reviewState(r, theme)}</td><td data-label="Companies">{r.companies ?? "–"}</td>
              <td data-do><button type="button" className="secondary" aria-label={`See list of ${r.name}`} aria-pressed={shown?.kind === "review" && shown.row.review_id === r.review_id} onClick={() => open({ kind: "review", row: r })}>See list</button></td>
            </tr>
          ))}
          {rows.length > 0 && (firsts.data ?? []).map((f) => (
            <tr key={`first-${f.version}`}>
              <td data-name>First list</td><td data-label="Delivery">–</td><td data-label="Status">Approved {day(f.approved_at)}</td><td data-label="Companies">{f.count}</td>
              <td data-do><button type="button" className="secondary" aria-label={`See the first list${(firsts.data ?? []).length > 1 ? ` of version ${f.version}` : ""}`} aria-pressed={shown?.kind === "first" && shown.version === f.version} onClick={() => open({ kind: "first", version: f.version })}>See list</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {shown?.kind === "list" && <ThemeList theme={theme} />}
      {shown?.kind === "review" && <ReviewList theme={theme} row={shown.row} />}
      {shown?.kind === "first" && <Members name="First list" members={(firsts.data ?? []).find((f) => f.version === shown.version)?.members ?? []} />}
    </section>
  );
}

/** The companies of a review's list, and what the review did with each. */
function ReviewList({ theme, row }: { theme: ThemeState; row: ReviewRow }) {
  const review = useReview({ taxonomyId: theme.taxonomy_id, version: row.version }, row.review_id);
  if (!review.data) return <><Failure of={review.error} />{review.isPending && <Loading />}</>;
  return <Members name={row.name} members={review.data.members} />;
}

function Members({ name, members }: { name: string; members: ReviewMember[] }) {
  return (
    <ListWindow rows={members} name={(m) => m.name} find="Find a company">{(found) => (
      <table className="tb-table phone-rows" aria-label={`List of ${name}`}>
        <thead><tr><th>Company</th><th>Status</th><th>Exposure</th><th>Reason</th></tr></thead>
        <tbody>{found.map((m) => <tr key={m.company_id}><td data-name><strong>{m.name}</strong></td><td data-label="Status">{MEMBER_STATUS[m.status]}</td><td data-label="Exposure">{memberLevel(m.rating)}</td><td data-label="Reason">{m.reason}</td></tr>)}</tbody>
      </table>
    )}</ListWindow>
  );
}

const inTheme = (r: CompanyRating) => r.decision !== "left_out" && r.decision !== "open" && r.rating !== "None" && r.rating !== "Unclear";

/** The list as it stands now: the companies that belong to the theme. */
function ThemeList({ theme }: { theme: ThemeState }) {
  const ratings = useRatings(refOf(theme), theme.ratings.submission);
  if (!ratings.data) return <><Failure of={ratings.error} />{ratings.isPending && <Loading />}</>;
  const rows = ratings.data.filter(inTheme);
  return (
    <ListWindow rows={rows} name={(r) => r.name} find="Find a company">{(found) => (
      <table className="tb-table phone-rows" aria-label="List of this theme">
        <thead><tr><th>Company</th><th>Exposure</th><th>Link</th><th>Reason</th></tr></thead>
        <tbody>{found.map((r) => <tr key={r.company_id}><td data-name><strong>{r.name}</strong></td><td data-label="Exposure">{EXPOSURE[r.rating]}</td><td data-label="Link">{r.links?.length ? linkNames(r.links).join(", ") : "–"}</td><td data-label="Reason">{r.rationale}</td></tr>)}</tbody>
      </table>
    )}</ListWindow>
  );
}
