import { useState } from "react";
import { Icon } from "../../../../components/Icon";
import { SidePanel } from "../../../../components/workbench/SidePanel";
import { plural } from "../figures/content.ts";
import { send } from "./api";
import { NOTE_KINDS, splitAtHits, type Code, type CodePart, type Note, type NoteKind, type Report } from "./reports";
import type { Change } from "./ReportSection";

/** A text with the words that have a note underlined. */
export const Marked = ({ text, notes }: { text: string; notes: Note[] }) =>
  <p className="dk-text">{splitAtHits(text, notes.map((n) => n.hit)).map((run, i) => (i % 2 ? <mark key={i} className="uk-mark">{run}</mark> : run))}</p>;

type Props = { report: Report; change: Change; mayChange: boolean };

/** What is wrong in which words, why, and the two decisions a person has. `part` is named where notes of several parts stand together. */
function NoteItem({ note, report, change, mayChange, part, onOpen }: Props & { note: Note; part?: string; onOpen?: () => void }) {
  const decide = (what: "use" | "keep") => change.mutate(() => send.decide(report, { [what]: [note.id] }));
  return (
    <li className="uk-note">
      <b className="dk-amber">{NOTE_KINDS[note.kind]}</b>
      {part && <button type="button" className="link-button" onClick={onOpen}>{part}</button>}
      <p><mark className="uk-mark">{note.hit}</mark></p>
      <p>{note.why}</p>
      {note.says && <p><small>{[note.says.title, note.says.place].filter(Boolean).join(", ")}</small>{note.says.quote}</p>}
      {note.fix && <p><small>Suggestion</small>{note.fix}</p>}
      {mayChange && (
        <span className="wg-actions">
          {note.fix && <button type="button" className="wg-button" disabled={change.isPending} onClick={() => decide("use")}><Icon name="Done" />Use the suggestion</button>}
          <button type="button" className="wg-button" disabled={change.isPending} onClick={() => decide("keep")}>Keep my wording</button>
        </span>
      )}
    </li>
  );
}

/** The notes on one text, beside it. */
export function NotesPanel({ part, notes, onClose, ...rest }: Props & { part: CodePart; notes: Note[]; onClose: () => void }) {
  return (
    <SidePanel title={part.title} tab="Notes" onClose={onClose}>
      <div className="dk-profile">
        {notes.length ? <ul className="uk-notes">{notes.map((n) => <NoteItem key={n.id} note={n} {...rest} />)}</ul> : <p className="muted">Nothing found in this text.</p>}
      </div>
    </SidePanel>
  );
}

/** All notes of the report, and below them what the Financial Reporting Council expects of it. */
export function Check({ report, code, change, mayChange, onOpen }: Props & { code: Code; onOpen: (section: string) => void }) {
  const [kind, setKind] = useState<NoteKind | "">("");
  const kinds = (Object.keys(NOTE_KINDS) as NoteKind[]).filter((k) => code.notes.some((n) => n.kind === k));
  const shown = code.notes.filter((n) => !kinds.includes(kind as NoteKind) || n.kind === kind);
  const fixes = shown.filter((n) => n.fix);
  const part = (key: string) => code.parts.find((p) => p.key === key)!;
  const sectionOf = (key: string) => code.sections.find((s) => s.parts.includes(key))!;
  return (
    <div className="uk-check">
      <div className="dk-head">
        <h3>{code.notes.length ? `${plural(code.notes.length, "note")} to look at` : "No notes on the texts"}</h3>
        <span className="wg-actions">
          {kinds.length > 1 && <select aria-label="Kind of note" value={kind} onChange={(e) => setKind(e.target.value as NoteKind | "")}><option value="">All kinds</option>{kinds.map((k) => <option key={k} value={k}>{NOTE_KINDS[k]}</option>)}</select>}
          {mayChange && fixes.length > 0 && <button type="button" className="wg-button" disabled={change.isPending} onClick={() => change.mutate(() => send.decide(report, { use: fixes.map((n) => n.id) }))}><Icon name="Done" />Use all suggestions</button>}
          {mayChange && <button type="button" className="wg-button" disabled={change.isPending} onClick={() => change.mutate(() => send.check(report))}><Icon name="Search" />Check again</button>}
        </span>
      </div>
      {code.check_failed && <p className="error-text" role="alert">ARP could not look for contradictions. Check again.</p>}
      {shown.length > 0 && <ul className="uk-notes scroll-box">{shown.map((n) => <NoteItem key={n.id} note={n} report={report} change={change} mayChange={mayChange} part={`${sectionOf(n.part).short}: ${part(n.part).title}`} onOpen={() => onOpen(sectionOf(n.part).key)} />)}</ul>}
      <section>
        <h3>What the Financial Reporting Council expects</h3>
        <ul className="uk-asks">{code.requirements.map((r) => <li key={r.text} data-met={r.met}><Icon name={r.met ? "Done" : "Not started"} /><span>{r.text}</span><small className={r.met ? undefined : "dk-amber"}>{r.met ? "Met" : "Points are open"}</small></li>)}</ul>
      </section>
    </div>
  );
}
