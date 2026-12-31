import { webSourceUrl } from "../lib/themeBuilder";
import type { S } from "../types";
import { GAP } from "../lib/gap";

/** The matched texts: title linked to its url (only an http(s) one; crawled), the keyword that matched, and the snippet. */
export function ThemeEvidenceList({ evidence }: { evidence: S["ThemeEvidence"][] }) {
  return (
    <ul className="plain-list">
      {evidence.map((e) => {
        const href = webSourceUrl({ source_url: e.url });
        return (
          <li key={e.content_hash}>
            {href ? <a href={href} target="_blank" rel="noreferrer">{e.title}</a> : e.title} <span className="muted">{e.keyword}{GAP}{e.snippet}</span>
          </li>
        );
      })}
    </ul>
  );
}
