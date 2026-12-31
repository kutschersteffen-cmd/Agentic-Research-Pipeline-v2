import { ConfidenceBadge, VerdictBadge } from "../../components/ConfidenceBadge";
import { linkNames } from "./linkTypes";
import { Pill, count } from "./parts";
import { NOT_READ, type CompanyRating } from "./themeApi";

type Tier = CompanyRating["rating"];
export const TIERS = ["High", "Medium", "Low", "None"] as const;
/** How much of its business a company does in the theme, in the words of the run. */
export const EXPOSURE: Record<Tier, string> = { Unclear: "Unclear", High: "Pure play", Medium: "Significant", Low: "Minor", None: "None" };

/** A rating the reading could not settle: a person chooses its exposure. */
export const isUnclear = (r: CompanyRating) => r.rating === "Unclear";

/** The share of revenue of a reading, rounded to one decimal place first: `52.7 to 79.3 %`, `90.7 %`; `–` without a reading. */
export function shareText(r: Pick<CompanyRating, "share_low" | "share_high" | "risks">) {
  if (r.risks == null) return "–";
  if (r.share_low == null || r.share_high == null) return "Not stated";
  const [low, high] = [r.share_low, r.share_high].map((x) => Math.round(x * 10) / 10);
  return low === high ? `${low} %` : `${low} to ${high} %`;
}

/** The reason to show in place of the rating; a correction by a person is a rating again. */
export const notRead = (r: CompanyRating) => (r.not_read && !r.correction ? NOT_READ[r.not_read] : null);

/** How many companies have which exposure, how many no model read, and who was left out. */
export function ratingCounts(all: CompanyRating[]) {
  const rows = all.filter((r) => r.decision !== "left_out");
  const read = rows.filter((r) => !notRead(r));
  const parts = (["Unclear", ...TIERS] as const).flatMap((t) => { const n = read.filter((r) => r.rating === t).length; return n ? [`${n} ${EXPOSURE[t]}`] : []; });
  const without = rows.length - read.length;
  if (without > 0) parts.push(`${without} without a search word or a matching passage, not read by the model`);
  const leftOut = all.filter((r) => r.decision === "left_out").map((r) => r.name);
  return `${count(rows.length, "company", "companies")}${parts.length ? `: ${parts.join(", ")}` : ""}.${leftOut.length ? ` Left out: ${leftOut.join(", ")}.` : ""}`;
}

/** The names of the proven links of a company, or "–". */
const linkText = (r: Pick<CompanyRating, "links">): string => (r.links?.length ? linkNames(r.links).join(", ") : "–");

/** `reading`: the table also has the columns of the company reading, between the exposure and the confidence. `links`: it has the column Link after the verdict. */
export const RatingHeads = ({ reading = false, links = false }: { reading?: boolean; links?: boolean }) => (
  <><th className="tb-w-verdict">Verdict</th>{links && <th className="tb-w-link">Link</th>}<th className="tb-w-exposure">Exposure</th>{reading && <><th className="tb-w-share">Share of revenue</th><th className="tb-w-risks">Risks / Opp.</th></>}<th className="tb-w-confidence">Confidence</th></>
);

/** The verdict, the exposure and the confidence of a company, the first and the last in colour. */
export function RatingCells({ of, reading = false, links = false }: { of: CompanyRating; reading?: boolean; links?: boolean }) {
  const reason = notRead(of);
  if (reason) return <><td>–</td>{links && <td className="tb-w-link" data-label="Link">–</td>}<td>{reason}</td>{reading && <><td className="tb-nowrap tb-w-share">–</td><td className="tb-nowrap tb-w-risks">–</td></>}<td className="tb-w-confidence">–</td></>;
  return (
    <>
      <td><VerdictBadge verdict={of.verdict ?? (of.rating === "None" ? "exclude" : "include")} /></td>
      {links && <td className="tb-w-link" data-label="Link">{linkText(of)}</td>}
      <td>{of.rating === "High" ? <strong>{EXPOSURE.High}</strong> : EXPOSURE[of.rating]}</td>
      {reading && <>
        <td className="tb-nowrap tb-w-share" data-label="Share of revenue">{shareText(of)}</td>
        <td className="tb-nowrap tb-w-risks" data-label="Risks / Opp.">{of.risks == null ? "–" : `${of.risks} / ${of.opportunities}`}</td>
      </>}
      <td className="tb-w-confidence"><ConfidenceBadge value={of.confidence} /></td>
    </>
  );
}

/** What a person did with the rating, or still has to do. */
export function ReviewTag({ of }: { of: CompanyRating }) {
  if (of.kept) return <>Kept from the last list</>; // a quarterly review keeps it as the last list had it
  if (of.correction) return <Pill tone="warn">Corrected</Pill>;
  if (of.decision === "open") return <>Awaiting review</>; // plain: amber stands once, in the note above the list
  return of.decision === "belongs" ? <>Decided: belongs</> : of.decision === "left_out" ? <>Left out</> : null;
}
