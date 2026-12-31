import { HoldButton } from "../../../../components/ui/HoldButton";
import "./proxy.css";
import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { activatable } from "../../../../lib/activatable";
import { projectHref } from "../../../../lib/argusProjects";
import { useContextSelection, type PanelSelection } from "../../../../lib/contextPanel";
import { useOpenPanel } from "../../../../lib/useOpenPanel";
import { reviewsApi } from "../../../stewardiq/proxybeacon/reviews";
import { dateText, dateTimeText, errorDetail, votesApi } from "../../../stewardiq/proxybeacon/votes";
import { useCanEdit } from "../useCanEdit";
import { ItemPanel } from "./ItemPanel";
import { PROXY, because, comparedText, count, directionText, factsHref, itemName, meetingApi, meetingQuery, providerText, standOf, standText, needsPerson, useMeetingsChanged, type Line, type MeetingPage } from "./meetings";
import { apiMessage } from "../../../../lib/apiError";
import { lastError, afterwards } from "../../../../lib/storing";
import { GAP } from "../../../../lib/gap";

const MIN_REOPEN = 20;

function Head({ page }: { page: MeetingPage }) {
  const filing = page.document;
  const facts = [
    page.meeting_date && `Meeting ${dateText(page.meeting_date)}`, page.cutoff_at && `cut-off ${dateText(page.cutoff_at)}`,
    filing && `${filing.form ?? "Filing"}${filing.filed_at ? ` filed ${dateText(filing.filed_at)}` : ""}`,
  ].filter(Boolean);
  return (
    <p className="aprj-back">
      <a href={projectHref(PROXY, "results")}>← All meetings</a><strong className="pxu-company">{page.company}</strong><span className="muted">{facts.join(GAP)}</span>
    </p>
  );
}

/** Reopening takes the release back, so it asks for a reason. */
function Reopen({ id }: { id: string }) {
  const changed = useMeetingsChanged();
  const [reason, setReason] = useState<string | null>(null);
  const reopen = useMutation({ mutationFn: (text: string) => meetingApi.reopen(id, text), onSuccess: () => changed() });
  if (reason === null) return <button type="button" className="secondary" onClick={() => setReason("")}>Reopen</button>;
  return (
    <form className="pxu-reopen" onSubmit={(e) => { e.preventDefault(); reopen.mutate(reason); }}>
      <label className="field-label">Why reopen it?<textarea rows={2} value={reason} autoFocus onChange={(e) => setReason(e.target.value)} /></label>
      <p className="muted">At least {MIN_REOPEN} characters. Proxy Desk sees the next release as a new version.</p>
      {reopen.isError && <p className="error-text" role="alert">{errorDetail(reopen.error)}</p>}
      <div className="row-actions"><button type="submit" className="primary-button" disabled={reason.trim().length < MIN_REOPEN || reopen.isPending} aria-busy={reopen.isPending}>Reopen</button><button type="button" className="secondary" onClick={() => setReason(null)}>Cancel</button></div>
    </form>
  );
}

/** The one thing to do next for this meeting. */
function NextAction({ page }: { page: MeetingPage }) {
  const id = page.meeting_id;
  const changed = useMeetingsChanged();
  const evaluate = useMutation({ mutationFn: () => votesApi.evaluate(id), onSuccess: () => changed() });
  // Items can be decided by hand even when the filing cannot be read, so the guidelines run in any case.
  const read = useMutation({ mutationFn: () => reviewsApi.load(id).finally(() => votesApi.evaluate(id)), onSettled: () => changed() });
  const release = useMutation({ mutationFn: () => meetingApi.release(id), onSettled: (_, error) => afterwards(error, changed()) });
  const stand = standOf(page);
  const failed = lastError(evaluate, read, release);
  return (
    <>
      {stand === "unread" && <button type="button" className="primary-button" disabled={read.isPending} aria-busy={read.isPending} onClick={() => read.mutate()}>Read the filing</button>}
      {stand === "apply" && <button type="button" className="primary-button" disabled={evaluate.isPending} aria-busy={evaluate.isPending} onClick={() => evaluate.mutate()}>Apply the guidelines</button>}
      {stand === "facts" && <a className="button-link primary-button" href={factsHref(id)}>Decide {count(page.facts_missing, "fact")}</a>}
      {stand === "ready" && <HoldButton className="primary-button" disabled={release.isPending} aria-busy={release.isPending} onHold={() => release.mutate()}>Release to Proxy Desk</HoldButton>}
      {failed && <p className="error-text" role="alert">{errorDetail(failed)}</p>}
    </>
  );
}

function StandBar({ page }: { page: MeetingPage }) {
  const canEdit = useCanEdit();
  const release = page.release;
  return (
    <div className="page-sub">
      {release
        ? <p className="page-what">Released {dateTimeText(release.released_at)} UTC by {release.released_by}, version {release.version}</p>
        : <p className="page-what" data-need={needsPerson(page) || undefined}>{standText(page)}</p>}
      <div className="scr-actions">
        {release && <a className="button-link secondary" href={`#/proxybeacon?meeting=${encodeURIComponent(page.meeting_id)}`}>Open in Proxy Desk</a>}
        {canEdit && (release ? <Reopen id={page.meeting_id} /> : <NextAction page={page} />)}
      </div>
    </div>
  );
}

function Items({ page, chosen, onPick }: { page: MeetingPage; chosen: string | null; onPick: (line: Line) => void }) {
  return (
    <div className="wb-scroll" role="region" aria-label="Items" tabIndex={0}>
      <table className="plain-table pxu-items">
        <thead><tr><th scope="col" className="aprj-wide-only">#</th><th scope="col">Item</th><th scope="col">ARP</th><th scope="col" className="aprj-wide-only">Because</th><th scope="col">Provider</th><th scope="col" className="aprj-wide-only">Compared</th></tr></thead>
        <tbody>
          {page.lines.map((line) => (
            <tr key={line.item.item_id} className="clickable-row" aria-current={line.item.item_id === chosen || undefined} {...activatable(() => onPick(line))}>
              <td className="mono aprj-wide-only">{line.item.item_number}</td>
              <td className="pxu-wrap">{itemName(line)}</td>
              <td><span data-need={line.open || undefined}>{directionText(line.direction)}</span></td>
              <td className="pxu-wrap muted aprj-wide-only">{because(line, page.facts)}</td>
              <td className={line.open || Object.keys(line.providers).length ? undefined : "muted"}>{providerText(line)}</td>
              <td className="aprj-wide-only"><span data-need={line.reason_missing || undefined}>{comparedText(line)}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** For and against as bars, once every item is decided. */
function Directions({ page }: { page: MeetingPage }) {
  const rows: [string, number, string][] = [["For", page.for, "approved"], ["Against", page.against, "none"], ["Abstain", page.abstain, "none"]];
  return (
    <dl className="aprj-bars" aria-label="Recommendations">
      {rows.filter(([, n]) => n > 0).map(([label, n, kind]) => (
        <div key={label}><dt>{label}</dt><dd><span className="aprj-bar" aria-hidden="true"><i data-kind={kind} style={{ width: `${(100 * n) / page.items}%` }} /></span><span className="mono">{n} of {page.items}</span></dd></div>
      ))}
    </dl>
  );
}

/** `#/argus/projects/proxy-usa/results/<meeting id>`: the meeting's items with ARP's recommendation; the picked one is in the panel. */
export function ProxyMeeting({ id, itemId }: { id: string; itemId: string | null }) {
  const meeting = useQuery(meetingQuery(id));
  const [picked, setPicked] = useState(itemId);
  const page = meeting.data;
  const line = page?.lines.find((l) => l.item.item_id === picked);
  const showPanel = useOpenPanel(!!line);
  const selection = useMemo<PanelSelection | null>(() => (page && line ? {
    title: `Item ${line.item.item_number ?? ""}`.trim(), detail: itemName(line), tabs: {},
    panes: [{ id: "item", label: "Item", content: <ItemPanel key={line.item.item_id} page={page} line={line} /> }],
  } : null), [page, line]);
  useContextSelection(selection);

  if (meeting.isError) return <p className="error-text" role="alert">{meeting.error.message.startsWith("404") ? "This meeting is not in the project." : `The meeting could not be loaded: ${apiMessage(meeting.error)}.`} <a href={projectHref(PROXY, "results")}>All meetings</a></p>;
  if (!page) return <p className="muted loading" role="status">Loading…</p>;
  return (
    <div className="aprj-body">
      <Head page={page} />
      <StandBar page={page} />
      {page.items > 0 && page.open === 0 && <Directions page={page} />}
      <Items page={page} chosen={picked} onPick={(l) => { setPicked(l.item.item_id); showPanel(); }} />
      <p className="muted">ARP gives a recommendation and never votes.</p>
    </div>
  );
}
