import { OriginalLink } from "../../components/OriginalPage";
import { API_BASE } from "../../api/client";
import type { CompanyRating } from "./themeApi";

/** What the filing says and why the rating is what it is. */
export function RatingEvidence({ rating, reason }: { rating: CompanyRating; reason: string }) {
  const { source } = rating;
  const where = source && `${source.title}${source.page ? `, page ${source.page}` : ""}`;
  return (
    <>
      {!rating.not_read && <h3>What the filing says</h3>}
      {source ? <blockquote>“{source.quote}”</blockquote> : !rating.not_read && <p>The run kept no quote for this rating.</p>}
      {source && <p>{source.url ? <OriginalLink title={source.title} src={source.url.startsWith("/") ? `${API_BASE}${source.url}` : source.url} quote={source.quote} page={source.page}>{where}</OriginalLink> : where}</p>}
      {rating.rationale && <><h3>{reason}</h3><p>{rating.rationale}</p></>}
    </>
  );
}
