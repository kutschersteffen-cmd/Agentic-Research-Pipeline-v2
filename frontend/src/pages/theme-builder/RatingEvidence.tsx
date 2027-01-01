import { Fragment } from "react";
import { EvidencePane } from "../../components/EvidencePane";
import { OriginalLink } from "../../components/OriginalPage";
import { API_BASE } from "../../api/client";
import { linkName } from "./linkTypes";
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

/** The same for the one source a person decides on: the original page itself. */
export const SourceOriginal = ({ source }: { source: Source }) => <EvidencePane key={`${source.url} ${source.quote}`} sources={[{ ...source, src: source.url, place: `${source.title}${source.page ? `, page ${source.page}` : ""}` }]} />;

/** What the filing says and why the rating is what it is. */
export function RatingEvidence({ rating, reason }: { rating: CompanyRating; reason: string }) {
  const { source } = rating;
  return (
    <>
      {!rating.not_read && <h3>What the filing says</h3>}
      {source ? <SourceOriginal source={source} /> : !rating.not_read && <p>The run kept no quote for this rating.</p>}
      {rating.rationale && <><h3>{reason}</h3><p>{rating.rationale}</p></>}
    </>
  );
}

/** How the company is linked to the theme: per proven link its name, quote and file; nothing before a run that read the types. */
export function HowLinked({ rating }: { rating: CompanyRating }) {
  const { links } = rating;
  if (links == null) return null;
  return (
    <>
      <h3>How it is linked</h3>
      {links.length === 0 ? <p>Read, but no link to the theme was proven.</p> : links.map((l, i) => <Fragment key={`${l.type}-${i}`}><h4>{linkName(l.type)}</h4><SourceQuote source={l.source} /></Fragment>)}
    </>
  );
}
