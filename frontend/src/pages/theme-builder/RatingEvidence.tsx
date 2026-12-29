import { OriginalLink } from "../../components/OriginalPage";
import { API_BASE } from "../../api/client";
import type { CompanyRating } from "./themeApi";

type Source = { quote: string; title: string; page?: number | null; url?: string | null };

/** A quote and the document it comes from, with the page when the document has pages. */
export function SourceQuote({ source }: { source: Source }) {
  const where = `${source.title}${source.page ? `, page ${source.page}` : ""}`;
  return (
    <>
      <blockquote>“{source.quote}”</blockquote>
      <p>{source.url ? <OriginalLink title={source.title} src={source.url.startsWith("/") ? `${API_BASE}${source.url}` : source.url} quote={source.quote} page={source.page}>{where}</OriginalLink> : where}</p>
    </>
  );
}

/** What the filing says and why the rating is what it is. */
export function RatingEvidence({ rating, reason }: { rating: CompanyRating; reason: string }) {
  const { source } = rating;
  return (
    <>
      {!rating.not_read && <h3>What the filing says</h3>}
      {source ? <SourceQuote source={source} /> : !rating.not_read && <p>The run kept no quote for this rating.</p>}
      {rating.rationale && <><h3>{reason}</h3><p>{rating.rationale}</p></>}
    </>
  );
}
