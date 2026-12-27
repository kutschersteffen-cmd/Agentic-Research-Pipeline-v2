import { useRef, type Ref } from "react";
import { Icon } from "../Icon";

/** The two questions the start page offers, and what an answer to each looks like. */
export const EXAMPLES = [
  { question: "By which year do RWE, E.ON, BASF, ENGIE, thyssenkrupp and Heidelberg Materials plan to stop using coal?", answer: "Target per company" },
  { question: "What share of the 2025 capital expenditure of RWE, BASF and thyssenkrupp was EU taxonomy-aligned?", answer: "Figure per company" },
];

/** The Ask card of the Research Desk, at the same place on every screen of it: the question, the report to attach and the button. */
export function AskBox({ text, onText, canAsk, onAsk, onFile, input }: {
  text: string; onText: (text: string) => void; canAsk: boolean; onAsk: () => void; onFile: (file: File) => void; input: Ref<HTMLTextAreaElement>;
}) {
  const ready = canAsk && text.trim() !== "";
  return (
    <section className="desk-ask" aria-label="Ask">
      <form data-box="chat" onSubmit={(e) => { e.preventDefault(); if (ready) onAsk(); }}>
        <textarea ref={input} aria-label="Question" maxLength={2000} value={text} onChange={(e) => onText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (ready) onAsk(); } }}
          placeholder="Name the companies and ask, for example about a target or a figure" />
        <div className="desk-ask-foot">
          <ReportPicker label="Attach a report" icon onFile={onFile} />
          <button type="submit" disabled={!ready}><Icon name="Send" />Ask</button>
        </div>
      </form>
    </section>
  );
}

/** A button that opens the file chooser for one report. */
export function ReportPicker({ label, icon, onFile }: { label: string; icon?: boolean; onFile: (file: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className="secondary" title="PDF, Word or Excel" onClick={() => input.current?.click()}>{icon && <Icon name="Upload" />}{label}</button>
      <input ref={input} type="file" hidden aria-label={label} accept=".pdf,.docx,.xlsx"
        onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) onFile(file); }} />
    </>
  );
}
