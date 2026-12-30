import type { ReactNode } from "react";
import { Icon } from "../../../../components/Icon";
import type { S } from "../../../../types";
import { send, type useReportChange } from "./api";
import type { Report } from "./reports";
import type { Drafts } from "./useDrafts";

export type Change = ReturnType<typeof useReportChange>;
type Props = {
  report: Report; section: S["DeskReportSection"]; change: Change; drafts: Drafts; mayChange: boolean;
  /** Inside a section of the UK Code: a smaller title, with what stands beside it and below its text; `asks` is the form an open part shows instead of the text field, `text` the text with its marks. */
  part?: { beside: ReactNode; below: ReactNode; asks?: ReactNode; text?: ReactNode };
};

/** One section: its text, or while it is open the question, what the record proposes, and a field to write in. */
export function ReportSection({ report, section, change, drafts, mayChange, part }: Props) {
  const point = report.open_points.find((p) => p.section === section.key && !("note" in p)); // a note stands beside the text
  const draft = drafts.texts[section.key] ?? null;
  const setDraft = (text: string | null) => drafts.set(section.key, text);
  const store = (text: string) => change.mutate(() => send.change(report, { sections: [{ key: section.key, text }] }), { onSuccess: () => setDraft(null) });
  const open = !!point && !section.text; // a text ARP wrote has a point too, but there is something to read
  const writing = mayChange && (draft !== null || open);
  const Title = part ? "h4" : "h3";
  return (
    <section>
      <div className="dk-head"><Title>{section.title}</Title>{part?.beside}{mayChange && !writing && <button type="button" className="link-button" aria-label={`Edit ${section.title}`} onClick={() => setDraft(section.text)}>Edit</button>}</div>
      {point && <p className="dk-amber">{point.question}</p>}
      {writing && point?.proposal && <div className="dk-proposal"><small>From the record as it is today</small><p>{point.proposal}</p><button type="button" className="wg-button" disabled={change.isPending} onClick={() => store(point.proposal!)}>Use the record</button></div>}
      {open && draft === null && part?.asks ? part.asks : writing ? (
        <form onSubmit={(e) => { e.preventDefault(); store(draft ?? ""); }}>
          <textarea rows={part && section.text ? 8 : 4} required={open} aria-label={section.title} value={draft ?? ""} onChange={(e) => setDraft(e.target.value)} />
          <span className="wg-actions">
            <button type="submit" className="wg-button" disabled={change.isPending}><Icon name="Save" />Save</button>
            {!open && <button type="button" className="wg-button" onClick={() => setDraft(null)}>Cancel</button>}
          </span>
        </form>
      ) : (part?.text ?? <p className="dk-text">{section.text}</p>)}
      {section.from_record && !writing && report.state === "draft" && <small>From the record, kept up to date until the report is sent for reading.</small>}
      {part?.below}
    </section>
  );
}
