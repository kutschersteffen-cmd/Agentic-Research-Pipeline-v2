import type { Source } from "./contents";
import { around } from "./words";

const SHOWN = 3000;

/** What was read of a study, with the finding's sentence marked, and where the study is. */
export function StudyText({ source, quote }: { source: Source; quote?: string }) {
  const parts = quote ? around(source.text, quote) : null;
  return (
    <>
      <blockquote className="rs-paper">
        {parts ? <>{parts[0]}<mark>{parts[1]}</mark>{parts[2]}</> : quote ?? `${source.text.slice(0, SHOWN)}${source.text.length > SHOWN ? "…" : ""}`}
      </blockquote>
      <p>
        <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>. {[source.authors, source.year].filter(Boolean).join(", ")}
        {source.abstract_only && <small>Only the abstract was read.</small>}
      </p>
    </>
  );
}
