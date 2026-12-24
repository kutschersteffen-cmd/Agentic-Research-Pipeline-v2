import { useRef } from "react";
import { Icon } from "../Icon";

const TRY = [
  "By which year do RWE, E.ON, BASF, ENGIE, thyssenkrupp and Heidelberg Materials plan to stop using coal?",
  "What share of the 2025 capital expenditure of RWE, BASF and thyssenkrupp was EU taxonomy-aligned?",
];

/** The question box of the Research Desk with its two suggestions; it stays at the same place on every screen. */
export function AskBox({ text, onText, canAsk, onAsk, onFile }: {
  text: string; onText: (text: string) => void; canAsk: boolean; onAsk: () => void; onFile: (file: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <section className="desk-ask" aria-label="Ask">
      <form onSubmit={(e) => { e.preventDefault(); if (canAsk && text.trim()) onAsk(); }}>
        <input ref={input} type="text" aria-label="Question" maxLength={2000} value={text} onChange={(e) => onText(e.target.value)}
          placeholder="Name the companies and ask, for example about a target or a figure" />
        <ReportPicker label="Attach a report" onFile={onFile} />
        <button type="submit" disabled={!canAsk || !text.trim()}><Icon name="Send" />Ask</button>
      </form>
      <div className="desk-try">
        <span>Try</span>
        {TRY.map((t) => <button key={t} type="button" className="secondary" title={t} onClick={() => { onText(t); input.current?.focus(); }}>{t}</button>)}
      </div>
    </section>
  );
}

/** A button that opens the file chooser for one report. */
export function ReportPicker({ label, onFile }: { label: string; onFile: (file: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className="secondary" title="PDF, Word or Excel" onClick={() => input.current?.click()}>{label}</button>
      <input ref={input} type="file" hidden aria-label={label} accept=".pdf,.docx,.xlsx"
        onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) onFile(file); }} />
    </>
  );
}
