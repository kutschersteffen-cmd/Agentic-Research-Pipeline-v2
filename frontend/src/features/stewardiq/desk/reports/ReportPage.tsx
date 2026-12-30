import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { detailOf } from "../../../../lib/board";
import { dayMonth } from "../../../../lib/issuer360";
import { useMe } from "../../../../lib/reviewer";
import { needsOther } from "../../../../lib/reviewKeys";
import { Switch } from "../../voting/Switch";
import { useDeskSettings } from "../standardsApi";
import { downloadReport, send, useReportChange, useReportDelete, useReportPictures } from "./api";
import { CasePicks } from "./CasePicks";
import { CodeReport } from "./CodeReport";
import { figureRows, formatsOf, pointsOpen, reportPath, REPORTS, type Format, type Report } from "./reports";
import { ReportSection, type Change } from "./ReportSection";
import { SignForm } from "./SignForm";
import type { Chart, Picture } from "./charts";
import { Preview } from "./Preview";
import { useChartData, useCharts } from "./useCharts";
import { useDrafts } from "./useDrafts";
import { useDrawn, type Drawn } from "./useDrawn";
import { VoiceContent } from "./VoiceContent";
import { Drafting } from "./Drafting";
import { Check } from "./Notes";
import { Slides } from "./Slides";
import { Sources } from "./Sources";
import { Icon } from "../../../../components/Icon";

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
function NextStep({ report, change, drawn, mayChange }: { report: Report; change: Change; drawn: Drawn; mayChange: boolean }) {
  const me = useMe();
  const second = useDeskSettings().data?.second_reader_reports ?? true;
  const navigate = useNavigate();
  const [sendingBack, setSendingBack] = useState(false);
  const [signing, setSigning] = useState(false);
  const signature = report.code?.signature;
  const open = report.open_points.length;
  const drafted = report.code?.parts.some((p) => p.sources.length > 0); // ARP wrote before
  const mayDraft = mayChange && report.code && report.state === "draft" && open > 0;
  const mayApprove = me?.role === "approver" && !(second && needsOther(me, report.authors));
  if (sendingBack) return <SendBack report={report} change={change} onDone={() => setSendingBack(false)} />;
  if (signing) return <SignForm report={report} change={change} onDone={() => setSigning(false)} />;
  const line = signature ? `Signed by ${signature.name}, ${signature.role}` : report.state === "approved" ? `Approved by ${report.approved_by} on ${dayMonth(report.approved_at!)}` : report.state === "in_review" ? "Being read" : open ? pointsOpen(open) : "No open points";
  const note = signature ? `Approved by ${signature.body} on ${dayMonth(signature.approved_on)}. Texts, figures and case studies stay as they were read.` : report.state === "approved" ? report.voice ? "Levels, classes and sources stay as they were read." : "Texts, figures and case studies stay as they were read."
    : report.state === "in_review" ? (mayApprove ? null : second ? "An approver who did not write it approves it." : "An approver approves it.") : report.sent_back ? `Sent back: ${report.sent_back}` : mayDraft && !drafted ? "ARP can write the draft from your sources. You check every text." : report.voice && "Everything comes from the record and is kept up to date until the report is sent for reading.";
  const run = (call: () => Promise<Report>) => change.mutate(call);
  return (
    <div className="dk-next">
      <p><b className={open && report.state === "draft" ? "dk-amber" : undefined}>{line}</b>{note && <small>{note}</small>}</p>
      {mayChange && (
        <span className="wg-actions">
          {mayDraft && <button type="button" className={drafted ? "wg-button" : "btn-primary"} disabled={change.isPending} onClick={() => run(() => send.draft(report))}><Icon name="Edit" />{drafted ? "Draft again" : "Draft the whole report"}</button>}
          {report.state === "draft" && <button type="button" className={mayDraft && !drafted ? "wg-button" : "btn-primary"} disabled={open > 0 || change.isPending || drawn.busy} aria-busy={drawn.busy} onClick={() => drawn.draw((pictures) => run(() => send.forReading(report, pictures)))}><Icon name="Send" />Send for reading</button>}
          {report.state === "in_review" && <button type="button" className="wg-button" onClick={() => setSendingBack(true)}>Send back</button>}
          {report.state === "in_review" && mayApprove && <button type="button" className="btn-primary" disabled={change.isPending} onClick={() => run(() => send.approval(report))}><Icon name="Approve" />Approve</button>}
          {report.state === "approved" && report.code && !signature && me?.role === "approver" && <button type="button" className="btn-primary" onClick={() => setSigning(true)}><Icon name="Approve" />Record the signature</button>}
          {report.state === "approved" && <button type="button" className="wg-button" disabled={change.isPending} onClick={() => change.mutate(() => send.newVersion(report), { onSuccess: (r) => void navigate(reportPath(r.id).slice(1)) })}>Make a new version</button>}
        </span>
      )}
    </div>
  );
}

function Download({ report, drawn }: { report: Report; drawn: Drawn }) {
  const formats = formatsOf(report.kind);
  const [format, setFormat] = useState(Object.keys(formats)[0] as Format);
  const file = useMutation({ mutationFn: (pictures: Picture[]) => downloadReport(report, format, pictures) });
  const busy = file.isPending || drawn.busy;
  const start = () => (report.state === "draft" ? drawn.draw(file.mutate) : file.mutate([]));
  return (
    <span className="wg-actions">
      {Object.keys(formats).length > 1 && <Switch label="Format" options={formats as Record<Format, string>} value={format} onChange={setFormat} />}
      <button type="button" className="wg-button" disabled={busy} aria-busy={busy} onClick={start}><Icon name="Download" />Download</button>
      {file.isError && <span className="error-text" role="alert">{detailOf(file.error)}</span>}
    </span>
  );
}

function Due({ report, change }: { report: Report; change: Change }) {
  const set = (due: string | null) => change.mutate(() => send.change(report, { due })); // read now: the field is back at its old value when the call runs
  return <label className="dk-due">Due <input type="date" value={report.due ?? ""} disabled={change.isPending} onChange={(e) => set(e.target.value || null)} /></label>;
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

const VIEWS = { report: "Report", sources: "Sources", check: "Check", preview: "Preview", slides: "Slides" };
const NO_CHARTS: Chart[] = [];
type View = keyof typeof VIEWS;

/** One report from draft to approved: what comes next on top, then the report as it will read. */
export function ReportPage({ report }: { report: Report }) {
  const change = useReportChange(report.id);
  const drafts = useDrafts();
  const mayChange = useMe()?.role !== "viewer";
  const writing = report.code?.drafting;
  const drafting = mayChange && report.state === "draft" && !writing;
  const charts = useCharts(report, change);
  const data = useChartData(report.year, report.state === "draft" ? charts.charts : NO_CHARTS);
  const { kept, failed, retry } = useReportPictures(report);
  const drawn = useDrawn(report.year, charts.charts);
  const [params, setParams] = useSearchParams();
  const asked = params.get("view") as View;
  const view = asked in VIEWS ? asked : "report";
  const record = (mayPick: boolean) => (
    <>
      <section>
        <h3>Figures {report.year}</h3>
        <dl className="dk-saved">{figureRows(report.figures).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      </section>
      <CasePicks report={report} change={change} mayChange={mayPick} />
    </>
  );
  return (
    <div className="dk-engagement dk-report">
      <p className="dk-back"><a href={`${REPORTS}?year=${report.year}`}>All reports</a></p>
      <div className="dk-head">
        <div><h2 className="dk-goal">{report.title}</h2><p className="muted">For {report.code ? `the ${report.audience}, one document` : report.audience}{!drafting && report.due ? `, due ${dayMonth(report.due)}` : ""}</p></div>
        {(mayChange || report.state !== "draft" || !charts.charts.length) && <Download report={report} drawn={drawn} />}
      </div>
      {writing ? <Drafting report={report} drafting={writing} change={change} mayChange={mayChange} /> : <NextStep report={report} change={change} drawn={drawn} mayChange={mayChange} />}
      {report.code?.draft_failed && <p className="error-text" role="alert">The draft could not be written. Try again.</p>}
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      {drawn.error && <p className="error-text" role="alert">{drawn.error}</p>}
      {failed && <p className="error-text" role="alert">The charts of this report could not be loaded. <button type="button" className="link-button" onClick={retry}>Try again</button></p>}
      {drawn.stage}
      {drafting && <Due report={report} change={change} />}
      {report.code && <Switch label="View" options={VIEWS} value={view} onChange={(v) => setParams(v === "report" ? {} : { view: v }, { replace: true })} />}
      {report.code && view === "sources" ? <Sources report={report} mayChange={drafting} /> : report.code && view === "check" ? <Check report={report} code={report.code} change={change} mayChange={drafting} onOpen={(section) => setParams({ section })} /> : report.code && view === "preview" ? <Preview report={report} code={report.code} charts={charts.charts} data={data} kept={kept} record={record(false)} /> : report.code && view === "slides" ? <Slides report={report} audience={params.get("for") === "clients" ? "clients" : "board"} onAudience={(audience) => setParams({ view, for: audience }, { replace: true })} charts={charts.charts} data={data} kept={kept} mayDownload={mayChange} /> : report.code ? <CodeReport report={report} code={report.code} change={change} drafts={drafts} mayChange={drafting} engagement={record(drafting)} charts={charts} data={data} kept={kept} /> : report.sections.map((s) => <ReportSection key={s.key} report={report} section={s} change={change} drafts={drafts} mayChange={drafting} />)}
      {report.voice ? <VoiceContent voice={report.voice} year={report.year} /> : !report.code && record(drafting)}
      {drafting && <Delete report={report} />}
    </div>
  );
}
