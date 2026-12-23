import type { InboxPart } from "../../lib/inbox";
import { reasonSentence } from "../../lib/routeReasons";

const WAITS = "Why it waits";
const REPORT = "From the report";

export function Facts({ rows }: { rows: { label: string; value: string }[] }) {
  return <dl className="ibx-facts">{rows.map((f, i) => <div key={i}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>;
}

function Lines({ title, lines }: { title: string; lines: string[] }) {
  return <section><h4>{title}</h4>{lines.map((l, i) => <p key={i}>{l}</p>)}</section>;
}

/** What a person reads before they decide a part: its facts, why it waits, and the sentences of the report on paper.
 * `fromReport`: the part rests on a report, so a missing sentence is said. */
export function PartBody({ part, fromReport }: { part: InboxPart; fromReport: boolean }) {
  const sections = part.sections ?? [];
  const linesOf = (title: string) => sections.filter((s) => s.title === title).flatMap((s) => s.lines);
  const waits = [...(part.reasons ?? []).map(reasonSentence), ...linesOf(WAITS)];
  const report = linesOf(REPORT);
  const quotes = part.quotes ?? [];
  return (
    <>
      {!!part.facts?.length && <Facts rows={part.facts} />}
      {waits.length > 0 && <Lines title={WAITS} lines={waits} />}
      {sections.filter((s) => s.title !== WAITS && s.title !== REPORT).map((s) => <Lines key={s.title} title={s.title} lines={s.lines} />)}
      {(fromReport || quotes.length > 0 || report.length > 0) && (
        <section>
          <h4>{REPORT}</h4>
          {report.map((l, i) => <p key={i}>{l}</p>)}
          {quotes.map((q, i) => (
            <figure key={i} className="ibx-quote"><blockquote data-box="paper">“{q.text}”</blockquote>{q.place && <figcaption>{q.place}</figcaption>}</figure>
          ))}
          {quotes.length === 0 && report.length === 0 && <p>ARP found no sentence about this.</p>}
        </section>
      )}
    </>
  );
}
