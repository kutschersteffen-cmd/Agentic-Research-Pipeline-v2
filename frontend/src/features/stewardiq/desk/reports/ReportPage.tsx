import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { detailOf } from "../../../../lib/board";
import { dayMonth } from "../../../../lib/issuer360";
import { useMe } from "../../../../lib/reviewer";
import { needsOther } from "../../../../lib/reviewKeys";
import type { S } from "../../../../types";
import { Switch } from "../../voting/Switch";
import { useDeskSettings } from "../standardsApi";
import { downloadReport, send, useReportChange, useReportDelete } from "./api";
import { CasePicks } from "./CasePicks";
import { figureRows, formatsOf, pointsOpen, reportPath, REPORTS, type Format, type Report } from "./reports";
import { VoiceContent } from "./VoiceContent";
import { Icon } from "../../../../components/Icon";

type Change = ReturnType<typeof useReportChange>;
type SectionProps = { report: Report; section: S["DeskReportSection"]; change: Change; mayChange: boolean };

/** One section: its text, or while it is open the question, what the record proposes, and a field to write in. */
function Section({ report, section, change, mayChange }: SectionProps) {
  const point = report.open_points.find((p) => p.section === section.key);
  const [draft, setDraft] = useState<string | null>(null);
  const store = (text: string) => change.mutate(() => send.change(report, { sections: [{ key: section.key, text }] }), { onSuccess: () => setDraft(null) });
  const writing = mayChange && (draft !== null || !!point);
  return (
    <section>
      <div className="dk-head"><h3>{section.title}</h3>{mayChange && !writing && <button type="button" className="link-button" aria-label={`Edit ${section.title}`} onClick={() => setDraft(section.text)}>Edit</button>}</div>
      {point && <p className="dk-amber">{point.question}</p>}
      {writing && point?.proposal && <div className="dk-proposal"><small>From the record as it is today</small><p>{point.proposal}</p><button type="button" className="wg-button" disabled={change.isPending} onClick={() => store(point.proposal!)}>Use the record</button></div>}
      {writing ? (
        <form onSubmit={(e) => { e.preventDefault(); store(draft ?? ""); }}>
          <textarea rows={4} required={!!point} aria-label={section.title} value={draft ?? ""} onChange={(e) => setDraft(e.target.value)} />
          <span className="wg-actions">
            <button type="submit" className="wg-button" disabled={change.isPending}><Icon name="Save" />Save</button>
            {!point && <button type="button" className="wg-button" onClick={() => setDraft(null)}>Cancel</button>}
          </span>
        </form>
      ) : <p className="dk-text">{section.text}</p>}
      {section.from_record && !writing && report.state === "draft" && <small>From the record, kept up to date until the report is sent for reading.</small>}
    </section>
  );
}

function SendBack({ report, change, onDone }: { report: Report; change: Change; onDone: () => void }) {
  const [reason, setReason] = useState("");
  return (
    <form className="dk-add" onSubmit={(e) => { e.preventDefault(); change.mutate(() => send.back(report, reason), { onSuccess: onDone }); }}>
      <div className="dk-row"><label htmlFor="dk-back-reason">What should change</label><textarea id="dk-back-reason" rows={2} required autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></div>
      <div className="dk-actions"><button type="submit" className="btn-primary" disabled={change.isPending}>Send back</button><button type="button" className="wg-button" onClick={onDone}>Cancel</button></div>
    </form>
  );
}

/** Where the report stands and the one step that comes next. */
function NextStep({ report, change, mayChange }: { report: Report; change: Change; mayChange: boolean }) {
  const me = useMe();
  const second = useDeskSettings().data?.second_reader_reports ?? true;
  const navigate = useNavigate();
  const [sendingBack, setSendingBack] = useState(false);
  const open = report.open_points.length;
  const mayApprove = me?.role === "approver" && !(second && needsOther(me, report.authors));
  if (sendingBack) return <SendBack report={report} change={change} onDone={() => setSendingBack(false)} />;
  const line = report.state === "approved" ? `Approved by ${report.approved_by} on ${dayMonth(report.approved_at!)}` : report.state === "in_review" ? "Being read" : open ? pointsOpen(open) : "No open points";
  const note = report.state === "approved" ? report.voice ? "Levels, classes and sources stay as they were read." : "Texts, figures and case studies stay as they were read."
    : report.state === "in_review" ? (mayApprove ? null : second ? "An approver who did not write it approves it." : "An approver approves it.") : report.sent_back ? `Sent back: ${report.sent_back}` : report.voice && "Everything comes from the record and is kept up to date until the report is sent for reading.";
  const run = (call: () => Promise<Report>) => change.mutate(call);
  return (
    <div className="dk-next">
      <p><b className={open && report.state === "draft" ? "dk-amber" : undefined}>{line}</b>{note && <small>{note}</small>}</p>
      {mayChange && (
        <span className="wg-actions">
          {report.state === "draft" && <button type="button" className="btn-primary" disabled={open > 0 || change.isPending} onClick={() => run(() => send.forReading(report))}><Icon name="Send" />Send for reading</button>}
          {report.state === "in_review" && <button type="button" className="wg-button" onClick={() => setSendingBack(true)}>Send back</button>}
          {report.state === "in_review" && mayApprove && <button type="button" className="btn-primary" disabled={change.isPending} onClick={() => run(() => send.approval(report))}><Icon name="Approve" />Approve</button>}
          {report.state === "approved" && <button type="button" className="wg-button" disabled={change.isPending} onClick={() => change.mutate(() => send.newVersion(report), { onSuccess: (r) => void navigate(reportPath(r.id).slice(1)) })}>Make a new version</button>}
        </span>
      )}
    </div>
  );
}

function Download({ report }: { report: Report }) {
  const formats = formatsOf(report.kind);
  const [format, setFormat] = useState(Object.keys(formats)[0] as Format);
  const file = useMutation({ mutationFn: () => downloadReport(report, format) });
  return (
    <span className="wg-actions">
      {Object.keys(formats).length > 1 && <Switch label="Format" options={formats as Record<Format, string>} value={format} onChange={setFormat} />}
      <button type="button" className="wg-button" disabled={file.isPending} aria-busy={file.isPending} onClick={() => file.mutate()}><Icon name="Download" />Download</button>
      {file.isError && <span className="error-text" role="alert">{detailOf(file.error)}</span>}
    </span>
  );
}

function Due({ report, change }: { report: Report; change: Change }) {
  return <label className="dk-due">Due <input type="date" value={report.due ?? ""} disabled={change.isPending} onChange={(e) => change.mutate(() => send.change(report, { due: e.target.value || null }))} /></label>;
}

/** A draft made by mistake; asked once more before it goes. */
function Delete({ report }: { report: Report }) {
  const [asking, setAsking] = useState(false);
  const navigate = useNavigate();
  const remove = useReportDelete(report, () => void navigate(`${REPORTS.slice(1)}?year=${report.year}`));
  if (!asking) return <p className="dk-delete"><button type="button" className="link-button" onClick={() => setAsking(true)}>Delete this draft</button></p>;
  return (
    <div className="dk-delete">
      <p>Delete this draft and the texts written in it?</p>
      <span className="wg-actions"><button type="button" className="wg-button" disabled={remove.isPending} onClick={() => remove.mutate()}><Icon name="Remove" />Delete</button><button type="button" className="wg-button" onClick={() => setAsking(false)}>Cancel</button></span>
      {remove.isError && <p className="error-text" role="alert">{detailOf(remove.error)}</p>}
    </div>
  );
}

/** One report from draft to approved: what comes next on top, then the report as it will read. */
export function ReportPage({ report }: { report: Report }) {
  const change = useReportChange(report.id);
  const mayChange = useMe()?.role !== "viewer";
  const drafting = mayChange && report.state === "draft";
  return (
    <div className="dk-engagement dk-report">
      <p className="dk-back"><a href={`${REPORTS}?year=${report.year}`}>All reports</a></p>
      <div className="dk-head">
        <div><h2 className="dk-goal">{report.title}</h2><p className="muted">For {report.audience}{!drafting && report.due ? `, due ${dayMonth(report.due)}` : ""}</p></div>
        <Download report={report} />
      </div>
      <NextStep report={report} change={change} mayChange={mayChange} />
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      {drafting && <Due report={report} change={change} />}
      {report.sections.map((s) => <Section key={s.key} report={report} section={s} change={change} mayChange={drafting} />)}
      {report.voice ? <VoiceContent voice={report.voice} year={report.year} /> : (
        <>
          <section>
            <h3>Figures {report.year}</h3>
            <dl className="dk-saved">{figureRows(report.figures).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
          </section>
          <CasePicks report={report} change={change} mayChange={drafting} />
        </>
      )}
      {drafting && <Delete report={report} />}
    </div>
  );
}
