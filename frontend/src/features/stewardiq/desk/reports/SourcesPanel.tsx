import { SidePanel } from "../../../../components/workbench/SidePanel";
import { sourceName, type CodePart } from "./reports";

/** What a text ARP drafted rests on: the words of our documents and approved answers, and figures from the record. */
export function SourcesPanel({ part, onClose }: { part: CodePart; onClose: () => void }) {
  return (
    <SidePanel title={part.title} tab="Sources" onClose={onClose}>
      <div className="dk-profile">
        <p className="muted">{part.own_words_pct} % of the words are your own: they stand in these sources or in the last report.</p>
        {part.sources.map((s, i) => (
          <section key={i}>
            <h3>{s.title}</h3>
            {s.value && <p>{s.value}</p>}
            {s.quote && <p className="uk-last">{s.quote}</p>}
            <small>{sourceName(s)}</small>
          </section>
        ))}
      </div>
    </SidePanel>
  );
}
