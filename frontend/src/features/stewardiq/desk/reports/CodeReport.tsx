import { useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { Icon } from "../../../../components/Icon";
import type { S } from "../../../../types";
import { send } from "./api";
import { LastAnswer } from "./LastAnswer";
import { Marked, NotesPanel } from "./Notes";
import { SourcesPanel } from "./SourcesPanel";
import { ReportSection, type Change } from "./ReportSection";
import { AddChart, ClickedPanel, EditChart } from "./ChartPanels";
import type { Chart, Picture } from "./charts";
import { AddKeyVote, KeyVotes } from "./KeyVotes";
import { EditedCharts, ShownCharts, type Clicked } from "./ReportCharts";
import { plural } from "../figures/content.ts";
import { lastName, partState, RHYTHMS, type Code, type CodePart, type Report } from "./reports";
import type { ChartData, Charts } from "./useCharts";
import type { Drafts } from "./useDrafts";

type Props = { report: Report; code: Code; change: Change; drafts: Drafts; mayChange: boolean; engagement: ReactNode; charts: Charts; data: ChartData; /** The charts of a report that was sent. */ kept?: Picture[] | null };
type Section = S["DeskReportSection"];
type Beside = "last" | "sources" | "notes" | "votes"; // what the right panel shows of a part
type OfCharts = { edit: string } | { add: true } | { clicked: Clicked }; // or of the charts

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

function Part({ part, section, onBeside, ...rest }: Omit<Props, "engagement" | "charts" | "data" | "kept"> & { part: CodePart; section: Section; onBeside: (what: Beside) => void }) {
  const { report, code, change, drafts, mayChange } = rest;
  const state = partState(part, section.text, section.from_record);
  const beside = !part.follows_record && <Rhythm part={part} report={report} change={change} mayChange={mayChange} />;
  const number = part.key === "eligible" && mayChange ? <EligibleItems report={report} code={code} change={change} /> : undefined;
  const votes = part.key === "key_votes";
  const words = votes && mayChange ? <button type="button" className="link-button" onClick={() => drafts.set(part.key, "")}>Write about them instead</button> : undefined;
  const notes = code.notes.filter((n) => n.part === part.key);
  const below = (
    <>
      {votes && <KeyVotes report={report} code={code} change={change} onAdd={mayChange ? () => onBeside("votes") : undefined} />}
      {section.text && number}
      {(state || part.last || notes.length > 0) && (
        <p className="uk-state">
          {state && <span className={part.unchecked ? "dk-amber" : undefined}>{state}</span>}
          {part.unchecked && mayChange && <button type="button" className="wg-button" disabled={change.isPending} aria-label={`Use this text: ${part.title}`} onClick={() => change.mutate(() => send.change(report, { checked: [part.key] }))}><Icon name="Done" />Use this text</button>}
          {notes.length > 0 && <button type="button" className="link-button uk-waiting" onClick={() => onBeside("notes")} aria-label={`Notes: ${part.title}`}>{plural(notes.length, "note")}</button>}
          {part.last && <button type="button" className="link-button" onClick={() => onBeside("last")} aria-label={`${lastName(part.last.source)}: ${part.title}`}>{lastName(part.last.source)}</button>}
          {part.sources.length > 0 && <button type="button" className="link-button" onClick={() => onBeside("sources")} aria-label={`Sources: ${part.title}`}>{plural(part.sources.length, "source")}</button>}
        </p>
      )}
    </>
  );
  return <ReportSection report={report} section={section} change={change} drafts={drafts} mayChange={mayChange} part={{ beside, below, asks: number ?? words, text: notes.length > 0 && <Marked text={section.text} notes={notes} /> || undefined }} />;
}

/** The report under the UK Stewardship Code: its sections at the left, one of them open (spec uk-stewardship-report). */
export function CodeReport({ engagement, ...props }: Props) {
  const { report, code, change, drafts, mayChange, charts, data, kept } = props;
  const [params, setParams] = useSearchParams();
  const [beside, setBeside] = useState<{ key: string; what: Beside } | null>(null);
  const [ofCharts, setOfCharts] = useState<OfCharts | null>(null);
  const show = (part: { key: string; what: Beside } | null, chart: OfCharts | null = null) => { setBeside(part); setOfCharts(chart); };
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
  const open = (key: string) => { show(null); setParams({ section: key }, { replace: true }); };
  const waits = (s: Code["sections"][number]) => report.open_points.some((p) => s.parts.includes(p.section) || (s.key === "p3" && p.section === "case_studies") || p.section === s.key);
  const part = (key: string) => code.parts.find((p) => p.key === key)!;
  const text = (key: string) => report.sections.find((s) => s.key === key)!;
  const looked = beside && part(beside.key);
  const edited = mayChange && ofCharts && "edit" in ofCharts ? charts.charts.find((c) => c.id === ofCharts.edit) : undefined;
  const add = (chart: Chart) => { charts.change([...charts.charts, chart]); show(null, { edit: chart.id }); };
  const [before, after] = [code.sections[at - 1], code.sections[at + 1]];
  return (
    <div className="uk-report">
      <nav ref={nav} className="uk-sections" aria-label="Sections">
        {code.sections.map((s) => <button key={s.key} type="button" aria-current={s === section ? "true" : undefined} onClick={() => open(s.key)}><span>{s.short}</span>{waits(s) && <i className="uk-open"><span className="visually-hidden">open points</span></i>}</button>)}
      </nav>
      <div className="uk-section" key={section.key}>
        <h3 ref={heading}>{section.title}</h3>
        {section.parts.map((key) => <Part key={key} {...props} part={part(key)} section={text(key)} onBeside={(what) => show({ key, what })} />)}
        {report.open_points.filter((p) => p.section === section.key).map((p) => <p key={p.question} className="dk-amber">{p.question}</p>)}
        {mayChange
          ? <EditedCharts section={section.key} all={charts} data={data} edited={edited?.id ?? null} onEdit={(id) => show(null, id === null ? null : { edit: id })} onAdd={() => show(null, { add: true })} onClicked={(clicked) => show(null, { clicked })} />
          : <ShownCharts charts={charts.charts.filter((c) => c.section === section.key)} data={data} kept={kept} onClicked={(clicked) => show(null, { clicked })} />}
        {section.key === "p3" && engagement}
        <div className="uk-turn">
          {before ? <button type="button" className="wg-button" onClick={() => open(before.key)}>{before.short}</button> : <span />}
          {after && <button type="button" className="wg-button" onClick={() => open(after.key)}>{after.short}</button>}
        </div>
      </div>
      {mayChange && ofCharts && "add" in ofCharts && <AddChart onAdd={(offer) => add(offer.make(section.key))} onClose={() => show(null)} />}
      {ofCharts && "clicked" in ofCharts && <ClickedPanel clicked={ofCharts.clicked} data={data} onClose={() => show(null)} />}
      {edited && <EditChart key={edited.id} chart={edited} data={data} onClose={() => show(null)} onChange={(chart) => charts.change(charts.charts.map((c) => (c.id === chart.id ? chart : c)))} onRemove={() => { charts.change(charts.charts.filter((c) => c.id !== edited.id)); show(null); }} />}
      {mayChange && beside?.what === "votes" && <AddKeyVote report={report} code={code} change={change} onClose={() => show(null)} />}
      {looked && beside?.what === "sources" && <SourcesPanel part={looked} onClose={() => show(null)} />}
      {looked && beside?.what === "notes" && <NotesPanel part={looked} notes={code.notes.filter((n) => n.part === looked.key)} report={report} change={change} mayChange={mayChange} onClose={() => show(null)} />}
      {looked?.last && beside?.what === "last" && <LastAnswer part={looked} last={looked.last} onClose={() => show(null)} busy={change.isPending}
        onTake={mayChange && !looked.kept ? (words) => change.mutate(() => send.change(report, { sections: [{ key: looked.key, text: words }] }), { onSuccess: () => drafts.set(looked.key, null) }) : null} />}
    </div>
  );
}
