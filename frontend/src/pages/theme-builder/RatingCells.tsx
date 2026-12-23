import { ConfidenceBadge, VerdictBadge } from "../../components/ConfidenceBadge";
import { ProposedTag } from "../../components/ProposedTag";
import { Pill, count } from "./parts";
import { NOT_READ, type CompanyRating } from "./themeApi";

type Tier = CompanyRating["rating"];
export const TIERS = ["High", "Medium", "Low", "None"] as const;
/** How much of its business a company does in the theme, in the words of the run. */
export const EXPOSURE: Record<Tier, string> = { High: "Pure play", Medium: "Significant", Low: "Minor", None: "None" };

/** The reason to show in place of the rating; a correction by a person is a rating again. */
export const notRead = (r: CompanyRating) => (r.not_read && !r.correction ? NOT_READ[r.not_read] : null);

/** How many companies have which exposure, how many no model read, and who was left out. */
export function ratingCounts(all: CompanyRating[]) {
  const rows = all.filter((r) => r.decision !== "left_out");
  const read = rows.filter((r) => !notRead(r));
  const parts = TIERS.flatMap((t) => { const n = read.filter((r) => r.rating === t).length; return n ? [`${n} ${EXPOSURE[t]}`] : []; });
  const without = rows.length - read.length;
  if (without > 0) parts.push(`${without} without a search word or a matching passage, not read by the model`);
  const leftOut = all.filter((r) => r.decision === "left_out").map((r) => r.name);
  return `${count(rows.length, "company", "companies")}${parts.length ? `: ${parts.join(", ")}` : ""}.${leftOut.length ? ` Left out: ${leftOut.join(", ")}.` : ""}`;
}

export const RatingHeads = () => <><th className="tb-w-verdict">Verdict</th><th className="tb-w-exposure">Exposure</th><th className="tb-w-confidence">Confidence</th></>;

/** The verdict, the exposure and the confidence of a company, the first and the last in colour. */
export function RatingCells({ of }: { of: CompanyRating }) {
  const reason = notRead(of);
  if (reason) return <><td>–</td><td>{reason}</td><td>–</td></>;
  return (
    <>
      <td><VerdictBadge verdict={of.verdict ?? (of.rating === "None" ? "exclude" : "include")} /></td>
      <td>{of.rating === "High" ? <strong>{EXPOSURE.High}</strong> : EXPOSURE[of.rating]}</td>
      <td><ConfidenceBadge value={of.confidence} /></td>
    </>
  );
}

/** What a person did with the rating, or still has to do. */
export function ReviewTag({ of }: { of: CompanyRating }) {
  if (of.correction) return <Pill tone="warn">Corrected</Pill>;
  if (of.decision === "open") return <span className="tb-nowrap"><ProposedTag>Awaiting review</ProposedTag></span>;
  return of.decision === "belongs" ? <>Decided: belongs</> : of.decision === "left_out" ? <>Left out</> : null;
}
