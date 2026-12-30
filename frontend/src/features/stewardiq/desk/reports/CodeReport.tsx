import { useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { Icon } from "../../../../components/Icon";
import type { S } from "../../../../types";
import { send } from "./api";
import { LastAnswer } from "./LastAnswer";
import { ReportSection, type Change } from "./ReportSection";
import { lastName, partState, RHYTHMS, type Code, type CodePart, type Report } from "./reports";
import type { Drafts } from "./useDrafts";

type Props = { report: Report; code: Code; change: Change; drafts: Drafts; mayChange: boolean; engagement: ReactNode };
type Section = S["DeskReportSection"];

function Rhythm({ part, report, change, mayChange }: { part: CodePart; report: Report; change: Change; mayChange: boolean }) {
  if (!mayChange) return <small className="uk-rhythm">{RHYTHMS[part.rhythm]}</small>;
  const choose = (rhythm: CodePart["rhythm"]) => change.mutate(() => send.change(report, { rhythms: [{ key: part.key, rhythm }] }));
  return (
    <select className="uk-rhythm" aria-label={`${part.title}: how often it is written`} value={part.rhythm} disabled={change.isPending} onChange={(e) => choose(e.target.value as CodePart["rhythm"])}>
      {Object.entries(RHYTHMS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  );
}

/** The number no source knows; the sentence around it is written from the record. */
function EligibleItems({ report, code, change }: { report: Report; code: Code; change: Change }) {
  const [items, setItems] = useState(String(code.eligible_items ?? ""));
  return (
    <form className="uk-eligible" onSubmit={(e) => { e.preventDefault(); change.mutate(() => send.change(report, { eligible_items: items ? Number(items) : null })); }}>
      <label>Items we could have voted on <input type="number" min={1} required={code.eligible_items === null} value={items} onChange={(e) => setItems(e.target.value)} /></label>
      <button type="submit" className="wg-button" disabled={change.isPending}><Icon name="Save" />Save the number</button>
    </form>
  );
}

function Part({ part, section, onLast, ...rest }: Omit<Props, "engagement"> & { part: CodePart; section: Section; onLast: () => void }) {
  const { report, code, change, drafts, mayChange } = rest;
  const state = partState(part, section.text, section.from_record);
  const beside = !part.follows_record && <Rhythm part={part} report={report} change={change} mayChange={mayChange} />;
  const number = part.key === "eligible" && mayChange ? <EligibleItems report={report} code={code} change={change} /> : undefined;
  const below = (
    <>
      {section.text && number}
      {part.last && <p className="uk-state">{state && <span>{state}</span>}<button type="button" className="link-button" onClick={onLast} aria-label={`${lastName(part.last.source)}: ${part.title}`}>{lastName(part.last.source)}</button></p>}
    </>
  );
  return <ReportSection report={report} section={section} change={change} drafts={drafts} mayChange={mayChange} part={{ beside, below, asks: number }} />;
}

/** The report under the UK Stewardship Code: its sections at the left, one of them open (spec uk-stewardship-report). */
export function CodeReport({ engagement, ...props }: Props) {
  const { report, code, change, drafts, mayChange } = props;
  const [params, setParams] = useSearchParams();
  const [beside, setBeside] = useState<string | null>(null);
  const at = Math.max(code.sections.findIndex((s) => s.key === params.get("section")), 0);
  const section = code.sections[at];
  const nav = useRef<HTMLElement>(null);
  useEffect(() => { // on a phone the sections are one row that scrolls: keep the open one in view
    const row = nav.current, current = row?.querySelector<HTMLElement>("[aria-current]");
    if (row && current) row.scrollLeft = current.offsetLeft - row.offsetLeft - 40;
  }, [at]);
  const heading = useRef<HTMLHeadingElement>(null);
  const shown = useRef(at);
  useEffect(() => { // the next section starts at its heading, however far down the last one was read
    if (shown.current !== at) heading.current?.scrollIntoView?.({ block: "start" });
    shown.current = at;
  }, [at]);
  const open = (key: string) => { setBeside(null); setParams({ section: key }, { replace: true }); };
  const waits = (s: Code["sections"][number]) => report.open_points.some((p) => s.parts.includes(p.section) || (s.key === "p3" && p.section === "case_studies"));
  const part = (key: string) => code.parts.find((p) => p.key === key)!;
  const text = (key: string) => report.sections.find((s) => s.key === key)!;
  const [before, after] = [code.sections[at - 1], code.sections[at + 1]];
  return (
    <div className="uk-report">
      <nav ref={nav} className="uk-sections" aria-label="Sections">
        {code.sections.map((s) => <button key={s.key} type="button" aria-current={s === section ? "true" : undefined} onClick={() => open(s.key)}><span>{s.short}</span>{waits(s) && <i className="uk-open"><span className="visually-hidden">open points</span></i>}</button>)}
      </nav>
      <div className="uk-section" key={section.key}>
        <h3 ref={heading}>{section.title}</h3>
        {section.parts.map((key) => <Part key={key} {...props} part={part(key)} section={text(key)} onLast={() => setBeside(key)} />)}
        {section.key === "p3" && engagement}
        <div className="uk-turn">
          {before ? <button type="button" className="wg-button" onClick={() => open(before.key)}>{before.short}</button> : <span />}
          {after && <button type="button" className="wg-button" onClick={() => open(after.key)}>{after.short}</button>}
        </div>
      </div>
      {beside && part(beside).last && <LastAnswer part={part(beside)} last={part(beside).last!} onClose={() => setBeside(null)} busy={change.isPending}
        onTake={mayChange && !part(beside).kept ? (words) => change.mutate(() => send.change(report, { sections: [{ key: beside, text: words }] }), { onSuccess: () => drafts.set(beside, null) }) : null} />}
    </div>
  );
}
