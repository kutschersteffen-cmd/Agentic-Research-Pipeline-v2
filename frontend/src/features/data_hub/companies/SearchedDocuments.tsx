import { Icon } from "../../../components/Icon";
import { documentHref } from "../library/format";
import { plural } from "./company360";
import type { Overview } from "./involvement";
import "./involvement.css";

type Searched = NonNullable<Overview["documents"]>[number];

const LANGUAGE = new Intl.DisplayNames("en", { type: "language" });

/** "3, 7 to 9": neighbouring pages as one range. */
function pageList(pages: number[]): string {
  const ranges: [number, number][] = [];
  for (const page of pages) {
    const last = ranges.at(-1);
    if (last && last[1] === page - 1) last[1] = page;
    else ranges.push([page, page]);
  }
  return ranges.map(([from, to]) => (from === to ? `${from}` : `${from} to ${to}`)).join(", ");
}

/** What the search could not see in a document: a person has to look there. */
function gapsOf(d: Searched): string[] {
  if (!d.searched) return ["Not searched: the document is not in the search index."];
  const gaps = [];
  if (d.empty_pages.length) gaps.push(`No readable text on ${d.empty_pages.length === 1 ? "page" : "pages"} ${pageList(d.empty_pages)}.`);
  if (d.words_fit === false) gaps.push(`No search words in ${LANGUAGE.of(d.language!)}, only in English and German.`);
  return gaps;
}

function factsOf(d: Searched): string {
  const language = d.searched && (d.language ? LANGUAGE.of(d.language) : "language not recognised");
  return [d.year ?? "year not known", d.pages && plural(d.pages, "page"), language].filter(Boolean).join(", ");
}

/** The documents of the company at the time of the word search, those with a gap first (spec nine-fact-schemas). */
export function SearchedDocuments({ documents }: { documents: Overview["documents"] }) {
  if (!documents) return <p className="muted">This search did not record its documents. Collect again.</p>;
  const rows = documents.map((d) => ({ d, gaps: gapsOf(d) })).sort((a, b) => Number(b.gaps.length > 0) - Number(a.gaps.length > 0));
  return (
    <ul className="inv-list inv-documents" aria-label="Documents of the search">
      {rows.map(({ d, gaps }) => (
        <li key={d.doc_id}>
          <p><a href={documentHref(d.doc_id)} target="_blank" rel="noopener noreferrer">{d.title}</a></p>
          <p className="muted">{factsOf(d)}</p>
          {gaps.map((gap) => <p key={gap} className="inv-note"><Icon name="Alert" />{gap}</p>)}
        </li>
      ))}
    </ul>
  );
}
