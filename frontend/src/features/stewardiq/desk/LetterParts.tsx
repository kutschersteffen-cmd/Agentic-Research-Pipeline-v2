import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { detailOf } from "../../../lib/board";
import { today } from "../../data_hub/companies/stewardshipPage";
import type { Campaign, Letter } from "./letters";
import { useLetterText } from "./lettersApi";
import { DayField } from "../../../components/DayField";
import { Icon } from "../../../components/Icon";

/** The small parts that one letter and the letters to many companies share. */

type PaperProps = { company: string; recipient: string | null; subject: string | null; text: string };

/** One of many letters as the company reads it. */
export function PaperOf({ campaign, letter }: { campaign: Campaign; letter: Letter }) {
  const words = useLetterText(campaign, letter.company_uuid);
  if (words.isError) return <p className="error-text" role="alert">{detailOf(words.error)}</p>;
  return <Paper company={letter.company} recipient={letter.recipient} subject={campaign.subject} text={words.data ?? ""} />;
}

/** The letter as the company reads it. */
export function Paper({ company, recipient, subject, text }: PaperProps) {
  return (
    <article className="dk-paper" aria-label={`Letter to ${company}`}>
      <p>{company}{recipient && <><br />{recipient}</>}</p>
      {subject && <h3>{subject}</h3>}
      <p className="dk-words">{text}</p>
    </article>
  );
}

const FORMATS = { docx: "Word", pdf: "PDF", xlsx: "Excel list" };
type Format = keyof typeof FORMATS;

/** `many` also offers the list and all letters in one file. */
export function Download({ many = false, onDownload }: { many?: boolean; onDownload: (format: Format, each: boolean) => Promise<void> }) {
  const [format, setFormat] = useState<Format>("docx");
  const [each, setEach] = useState(true);
  const file = useMutation({ mutationFn: () => onDownload(format, each) });
  return (
    <>
      <span className="dk-download">
        <select aria-label="Format" value={format} onChange={(e) => setFormat(e.target.value as Format)}>
          {(Object.keys(FORMATS) as Format[]).filter((f) => many || f !== "xlsx").map((f) => <option key={f} value={f}>{FORMATS[f]}</option>)}
        </select>
        {many && format !== "xlsx" && (
          <select aria-label="Files" value={each ? "each" : "one"} onChange={(e) => setEach(e.target.value === "each")}>
            <option value="each">One file per company</option><option value="one">All in one file</option>
          </select>
        )}
        <button type="button" className="wg-button" disabled={file.isPending} aria-busy={file.isPending} onClick={() => file.mutate()}><Icon name="Download" />Download</button>
      </span>
      {file.isError && <p className="error-text" role="alert">{detailOf(file.error)}</p>}
    </>
  );
}

/** Tells ARP the day a person sent the letters; ARP itself sends none. */
export function MarkAsSent({ onSent, pending }: { onSent: (day: string) => void; pending: boolean }) {
  const [day, setDay] = useState(today);
  return (
    <form className="dk-inline" onSubmit={(e) => { e.preventDefault(); onSent(day); }}>
      <label className="field-label">Sent on<DayField required max={today()} value={day} onChange={setDay} /></label>
      <button type="submit" className="btn-primary" disabled={pending} aria-busy={pending}>Mark as sent</button>
    </form>
  );
}

type AskProps = { button: string; label: string; onSave: (text: string) => void; pending: boolean; link?: boolean };

/** A button that asks for a reason in place before it acts. */
export function AskFirst({ button, label, onSave, pending, link = false }: AskProps) {
  const [text, setText] = useState<string | null>(null);
  if (text === null) return <button type="button" className={link ? "link-button" : "wg-button"} onClick={() => setText("")}>{button}</button>;
  return (
    <form className="dk-inline" onSubmit={(e) => { e.preventDefault(); onSave(text); }}>
      <label className="field-label dk-grow">{label}<input autoFocus required value={text} onChange={(e) => setText(e.target.value)} /></label>
      <button type="submit" className="wg-button" disabled={pending || !text.trim()} aria-busy={pending}>{button}</button>
      <button type="button" className="link-button" onClick={() => setText(null)}>Cancel</button>
    </form>
  );
}

type SavedProps = { label: string; value: string; rows?: number; hideLabel?: boolean; placeholder?: string; readOnly: boolean; onSave: (text: string) => void };

/** A text that is saved when the person leaves it. */
export function SavedText({ label, value, rows, hideLabel = false, placeholder, readOnly, onSave }: SavedProps) {
  const [typed, setTyped] = useState<string | null>(null);
  const [stored, setStored] = useState(value);
  if (stored !== value) { // saved, or put back to what the record says
    setStored(value);
    setTyped(null);
  }
  const field = {
    "aria-label": label, value: typed ?? value, placeholder, readOnly,
    onChange: (e: { target: { value: string } }) => setTyped(e.target.value),
    onBlur: () => { if (typed !== null && typed.trim() !== value) onSave(typed.trim()); },
  };
  const input = rows ? <textarea rows={rows} {...field} /> : <input {...field} />;
  return hideLabel ? input : <label className="field-label">{label}{input}</label>;
}
