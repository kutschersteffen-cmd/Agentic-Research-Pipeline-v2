import type { InboxPart } from "../../lib/inbox";
import { EvidencePane } from "../EvidencePane";
import { entryWords } from "../../features/data_hub/library/format";
import { reasonSentence } from "../../lib/routeReasons";

const WAITS = "Why it waits";
const REPORT = "From the report";

/** Labels of the server that name one value twice: as it is, and as it would be. */
const PAIRS: [before: string, now: string][] = [["Value now", "New value"], ["Value before", "Value"], ["Rating now", "Proposed"], ["Policy says", "Changed to"]];
type Fact = { label: string; value: string };

/** The old and the new value of a part, taken out of its facts; null where there is only one. */
export function changeOf(facts: Fact[]): { before: Fact; now: Fact; rest: Fact[] } | null {
  for (const [a, b] of PAIRS) {
    const [before, now] = [facts.find((f) => f.label === a), facts.find((f) => f.label === b)];
    if (before && now) return { before, now, rest: facts.filter((f) => f !== before && f !== now) };
  }
  return null;
}

/** The new value beside the old one. */
function BeforeAndNow({ before, now }: { before: Fact; now: Fact }) {
  return (
    <dl className="ibx-change">
      <div><dt>{before.label}</dt><dd><del>{before.value}</del></dd></div>
      <div><dt>{now.label}</dt><dd><ins>{now.value}</ins></dd></div>
    </dl>
  );
}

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
  const report = linesOf(REPORT).map((l) => (l.startsWith("object:") ? entryWords(l) : l)).filter(Boolean); // a code of the report reads as words, or is left out
  const quotes = part.quotes ?? [];
  const change = changeOf(part.facts ?? []);
  const checked = (part.facts ?? []).find((f) => f.label === "New value" || f.label === "Value")?.value.split(" ")[0]; // its number, without the unit
  const facts = change?.rest ?? part.facts ?? [];
  return (
    <>
      {change && <BeforeAndNow before={change.before} now={change.now} />}
      {facts.length > 0 && <Facts rows={facts} />}
      {waits.length > 0 && <Lines title={WAITS} lines={waits} />}
      {sections.filter((s) => s.title !== WAITS && s.title !== REPORT).map((s) => <Lines key={s.title} title={s.title} lines={s.lines} />)}
      {(fromReport || quotes.length > 0 || report.length > 0) && (
        <section>
          <h4>{REPORT}</h4>
          {report.map((l, i) => <p key={i}>{l}</p>)}
          {quotes.length > 0 && <EvidencePane sources={quotes.map((q) => ({ ...q, quote: q.text, title: q.title || q.place || "Source" }))} value={checked} />}
          {quotes.length === 0 && report.length === 0 && <p>ARP found no sentence about this.</p>}
        </section>
      )}
    </>
  );
}
