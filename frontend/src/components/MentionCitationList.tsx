import { OriginalLink } from "./OriginalPage";
import { GroundedBadge } from "./ConfidenceBadge";
import type { MentionCitation } from "../types";

interface Props {
  citations: MentionCitation[];
}

/** Emerging Themes' evidence list -- deliberately not `CitationList`, which
 * hard-requires a `Citation`'s doc_type/source_filename/page to open the
 * cited document in the docked SourcePanel. A `MentionCitation` points at
 * a news or filing address: the window shows its original page where ARP holds
 * the document, else the way to the publisher. */
export function MentionCitationList({ citations }: Props) {
  if (citations.length === 0) return null;
  return (
    <ul className="citation-list">
      {citations.map((c, ci) => (
        <li key={ci}>
          <GroundedBadge grounded={c.grounded} /> [{c.source_type}] "{c.quote}"{" "}
          <OriginalLink title={c.source_type} src={c.url} quote={c.quote}>source</OriginalLink>
        </li>
      ))}
    </ul>
  );
}
