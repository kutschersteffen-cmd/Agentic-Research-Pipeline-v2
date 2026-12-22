import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContextSelection, useRowPick, useShowSource, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { queryKeys } from "../../../lib/queryClient";
import { Dossier } from "./Dossier";
import { ItemDetail } from "./ItemDetail";
import { SourceBody } from "./SourceColumn";
import { datesLine, dateText, directionWord, errorDetail, firedIds, frozenLine, ITEM_TABS, inTab, localInput, needsYou, saveText, splitIds, voteKeys, votesApi, type ItemTab, type MeetingDetail, type MeetingItem, type MeetingRow } from "./votes";

/** Keeps the open item in the address (`?meeting=M1&item=M1-3`) without a navigation, so a reload opens it again. */
function keepItemInAddress(meetingId: string | null, itemId: string | null) {
  if (!meetingId || !itemId) return;
  const [path, query = ""] = window.location.hash.split("?");
  const params = new URLSearchParams(query);
  if (params.get("meeting") === meetingId && params.get("item") === itemId) return;
  params.set("meeting", meetingId);
  params.set("item", itemId);
  window.history.replaceState(null, "", `${path}?${params.toString()}`);
}

/** `#/proxybeacon`: meetings, their items with the trace behind each recommendation, and the source of the picked fact. */
export function Ballots({ meetingParam, itemParam = null }: { meetingParam: string | null; itemParam?: string | null }) {
  const me = useMe();
  const canWrite = me != null && me.role !== "viewer";
  const list = useQuery({ queryKey: voteKeys.meetings, queryFn: votesApi.meetings });
  const rows = list.data ?? [];
  const significantList = useQuery({ queryKey: voteKeys.significant, queryFn: votesApi.significant });
  const significant = new Set((significantList.data ?? []).map((e) => e.item_id));
  const [tab, setTab] = useState<ItemTab>("all");
  const [meetingId, setMeetingId] = useState<string | null>(meetingParam);
  const [itemId, setItemId] = useState<string | null>(itemParam);
  useEffect(() => keepItemInAddress(meetingId, itemId), [meetingId, itemId]);
  const [factId, setFactId] = useState<string | null>(null);
  const showSource = useShowSource();
  const pick = useRowPick();
  const pickFact = useCallback((id: string | null) => { setFactId(id); if (id) showSource(); }, [showSource]);

  const splits = useQueries({ queries: rows.map((m) => ({ queryKey: voteKeys.split(m.meeting_id), queryFn: () => votesApi.split(m.meeting_id) })) });
  const splitSet = new Set(splits.flatMap((q) => (q.data ? splitIds(q.data) : [])));
  const details = useQueries({ queries: rows.map((m) => ({ queryKey: voteKeys.meeting(m.meeting_id), queryFn: () => votesApi.meeting(m.meeting_id) })) });
  const loaded = details.flatMap((d) => (d.data ? [d.data] : []));
  const picked = useQuery({ queryKey: voteKeys.meeting(meetingId ?? ""), queryFn: () => votesApi.meeting(meetingId!), enabled: meetingId !== null });
  const meeting = picked.data ?? null;

  const needs = rows.reduce((n, m) => n + m.open_items, 0);
  const count = (t: ItemTab) => (t === "needs" ? needs : t === "significant" ? significant.size : t === "split" ? splitSet.size : loaded.reduce((n, d) => n + d.items.filter((i) => inTab(i, t)).length, 0));
  const has = (m: MeetingRow) => {
    const d = loaded.find((x) => x.meeting_id === m.meeting_id);
    return tab === "all" || !d || d.items.some((i) => inTab(i, tab, significant, splitSet));
  };
  // A meeting named in the address that is not open is added on top, without a count.
  const shown: (MeetingRow | MeetingDetail)[] = [...rows.filter(has)];
  if (meeting && !rows.some((m) => m.meeting_id === meeting.meeting_id)) shown.unshift(meeting);
  const items = meeting ? meeting.items.filter((i) => inTab(i, tab, significant, splitSet) || i.item_id === itemId) : [];
  const item = meeting?.items.find((i) => i.item_id === itemId) ?? null;
  const fact = meeting?.facts.find((f) => f.fact_id === factId) ?? null;
  const version = useQuery({ queryKey: voteKeys.version, queryFn: votesApi.guidelinesVersion });

  // The item's detail and its source live in the context panel, not on the page (spec research-workbench, decisions 7 and 9).
  const frozen = meeting?.frozen_at != null;
  const selection = useMemo<PanelSelection | null>(() => {
    if (!meeting) return null;
    return {
      title: item ? `${meeting.company_name ?? meeting.meeting_id} · item ${item.item_number ?? ""}`.trim() : (meeting.company_name ?? meeting.meeting_id),
      detail: item?.description ?? undefined,
      panes: item ? [
        { id: "item", label: "Item", content: <ItemDetail item={item} meeting={meeting} me={me} frozen={frozen} pickedFact={factId} onPickFact={pickFact} /> },
        { id: "dossier", label: "Dossier", content: <Dossier itemId={item.item_id} canWrite={canWrite} /> },
      ] : undefined,
      tabs: { source: <SourceBody meeting={meeting} fact={item ? fact : null} /> },
    };
  }, [meeting, item, me, frozen, factId, fact, pickFact, canWrite]);
  useContextSelection(selection);

  const pickMeeting = (id: string) => {
    setMeetingId(id);
    setItemId(null);
    setFactId(null);
  };

  return (
    <>
      <div className="pb-bar">
        <div className="sub-nav pb-itemtabs" role="group" aria-label="Items">
          {ITEM_TABS.map(([id, label]) => (
            <button key={id} type="button" className={id === tab ? "nav-tab active" : "nav-tab"} aria-pressed={id === tab} onClick={() => setTab(id)}>
              {label} <span className={id === "needs" && needs > 0 ? "pb-amber" : "muted"}>{count(id)}</span>
            </button>
          ))}
        </div>
        <div className="pb-bar2">
          <ExportCsv meeting={meetingId} path="export.csv" label="Export decisions (CSV)" file="decisions" />
          <ExportCsv meeting={meetingId} path="export-split.csv" label="Split decisions (CSV)" file="split-decisions" />
          {version.data !== undefined && <span className="muted">Guidelines version {version.data}</span>}
          <a href="#/proxybeacon/policy">Policy and backtest</a>
        </div>
      </div>
      {list.isError && <p className="error-text" role="alert">The meetings could not be loaded: {errorDetail(list.error)}</p>}
      <div className="pb-cols">
        <section className="pb-col" aria-label="Meetings">
          <h2>Meetings</h2>
          {list.isSuccess && shown.length === 0 && <p className="muted">No meeting has recommendations or facts yet.</p>}
          <ul className="pb-meetings">
            {shown.map((m) => (
              <li key={m.meeting_id}>
                <button type="button" className="pb-meeting" aria-current={m.meeting_id === meetingId ? "true" : undefined} onClick={() => pickMeeting(m.meeting_id)}>
                  <span className="pb-name">{m.company_name ?? m.meeting_id}</span>
                  <span className="muted">{m.meeting_date ? dateText(m.meeting_date) : "No date"}{"items" in m && typeof m.items === "number" ? ` · ${m.items} items` : ""}</span>
                  {"open_items" in m && m.open_items > 0 && <span className="pb-amber">{m.open_items} open</span>}
                  {(m.frozen_at ?? (m.meeting_id === meeting?.meeting_id ? meeting.frozen_at : null)) && <span>Frozen</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>
        <section className="pb-col pb-items" aria-label="Items">
          {!meeting ? (
            <>
              <h2>Items</h2>
              <p className="muted">{meetingId && picked.isError ? errorDetail(picked.error) : "Pick a meeting to see its items."}</p>
            </>
          ) : (
            <>
              <h2>{meeting.company_name ?? meeting.meeting_id}{meeting.meeting_date ? ` · ${dateText(meeting.meeting_date)}` : ""}</h2>
              <MeetingBar meeting={meeting} canWrite={canWrite} />
              <GapSearch meeting={meeting} canWrite={canWrite} />
              <Dates meeting={meeting} canWrite={canWrite} />
              {items.length === 0 ? <p className="muted">No items in this tab.</p> : (
                <table className="pb-rows">
                  <thead><tr><th>#</th><th>Item</th><th>Management</th><th>Recommendation</th></tr></thead>
                  <tbody>
                    {items.map((i) => <ItemRow key={i.item_id} item={i} open={i.item_id === itemId} onPick={() => pick(i.item_id === itemId, () => { setItemId(i.item_id); setFactId(null); }, () => { setItemId(null); setFactId(null); })} />)}
                  </tbody>
                </table>
              )}
            </>
          )}
        </section>
      </div>
    </>
  );
}

function ItemRow({ item, open, onPick }: { item: MeetingItem; open: boolean; onPick: () => void }) {
  const r = item.recommendation;
  const dir = directionWord(r);
  const fired = r ? firedIds(r) : [];
  return (
    <tr data-row className={needsYou(item) ? "pb-row" : "pb-row pb-done"} aria-selected={open} onClick={onPick}>
      <td className="pb-num">{item.item_number}</td>
      <td className="pb-text">
        <button type="button" className="pb-item" aria-expanded={open}>{item.description}</button>
        {fired.length > 0 && <span className="pb-ids">{fired.join(" · ")}</span>}
      </td>
      <td className="muted">Mgmt {item.management_recommendation ?? "–"}</td>
      <td className={dir.amber ? "pb-dir pb-amber" : "pb-dir"}>
        <i className={dir.check ? "pb-dot pb-check" : dir.ring ? "pb-dot pb-ring" : r ? "pb-dot" : "pb-dot pb-none"} aria-hidden="true" />
        {dir.word}
        {r?.policy_version === 0 && <span className="muted"> Illustrative draft</span>}
      </td>
    </tr>
  );
}

/** Evaluate and freeze, or the line that says the meeting is frozen. */
function MeetingBar({ meeting, canWrite }: { meeting: MeetingDetail; canWrite: boolean }) {
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const frozen = meeting.frozen_at != null;
  const freeze = useQuery({ queryKey: voteKeys.freeze(meeting.meeting_id), queryFn: () => votesApi.freeze(meeting.meeting_id), enabled: frozen });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] });
    void qc.invalidateQueries({ queryKey: queryKeys.waiting });
  };
  const evaluate = useMutation({ mutationFn: () => votesApi.evaluate(meeting.meeting_id), onSuccess: refresh });
  const doFreeze = useMutation({ mutationFn: () => votesApi.freezeMeeting(meeting.meeting_id), onSuccess: () => { setAsking(false); refresh(); } });
  const allEvaluated = meeting.items.length > 0 && meeting.items.every((i) => i.recommendation);
  const failed = evaluate.error ?? doFreeze.error;
  if (frozen) return <p className="pb-frozen">{freeze.data ? frozenLine(freeze.data) : "Frozen"}</p>;
  if (!canWrite) return null;
  return (
    <div className="pb-bar2">
      {asking ? (
        <>
          <span>Freeze {meeting.company_name} · {meeting.meeting_date ? dateText(meeting.meeting_date) : meeting.meeting_id}? Its policy results can no longer change.</span>
          <button type="button" disabled={doFreeze.isPending} onClick={() => doFreeze.mutate()}>Freeze</button>
          <button type="button" className="secondary" onClick={() => setAsking(false)}>Cancel</button>
        </>
      ) : (
        <>
          <button type="button" disabled={evaluate.isPending} onClick={() => evaluate.mutate()}>Evaluate meeting</button>
          <button type="button" className="secondary" disabled={!allEvaluated} onClick={() => setAsking(true)}>Freeze recommendations</button>
          {!allEvaluated && <span className="muted">Evaluate every item first</span>}
        </>
      )}
      {failed && <p className="error-text" role="alert">{errorDetail(failed)}</p>}
    </div>
  );
}

const IN_FLIGHT = ["queued", "running"];

/** "Find missing facts": the search of the meeting's other filings, and what the last one gave. */
function GapSearch({ meeting, canWrite }: { meeting: MeetingDetail; canWrite: boolean }) {
  const qc = useQueryClient();
  const id = meeting.meeting_id;
  const log = useQuery({
    queryKey: voteKeys.gaps(id), queryFn: () => votesApi.gaps(id),
    refetchInterval: (q) => (q.state.data && IN_FLIGHT.includes(q.state.data.status ?? "") ? 2000 : false),
  });
  const start = useMutation({ mutationFn: () => votesApi.findGaps(id), onSuccess: () => qc.invalidateQueries({ queryKey: voteKeys.gaps(id) }) });
  const status = log.data?.status ?? null;
  const last = useRef(status);
  useEffect(() => {  // a search that ends has evaluated the meeting again: show the new recommendations
    if (last.current != null && IN_FLIGHT.includes(last.current) && status != null && !IN_FLIGHT.includes(status)) {
      void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] });
      void qc.invalidateQueries({ queryKey: queryKeys.waiting });
    }
    last.current = status;
  }, [status, qc]);
  const frozen = meeting.frozen_at != null;
  const going = status != null && IN_FLIGHT.includes(status);
  if (frozen && status == null) return null;
  const results = log.data?.results ?? [];
  const keys = (s: string) => results.filter((r) => r.status === s).map((r) => (r.director ? `${r.fact_key} (${r.director})` : r.fact_key));
  const lines = [["found", "Found"], ["not_found", "Not disclosed"], ["error", "Not read"]] as const;
  const counts = lines.flatMap(([s, label]) => (keys(s).length ? [`${keys(s).length} ${label.toLowerCase()}`] : []));
  return (
    <div className="pb-bar2" aria-label="Missing facts">
      {canWrite && !frozen && <button type="button" className="secondary" disabled={going || start.isPending} onClick={() => start.mutate()}>Find missing facts</button>}
      {going && <span role="status" className="muted">Searching the other filings …</span>}
      {status === "failed" && <span role="alert" className="error-text">Search failed: {log.data?.error ?? "unknown reason"}</span>}
      {status === "done" && (
        <details>
          <summary role="status" className="muted">{["Search done", ...counts].join(" · ")}</summary>
          <ul className="muted">
            {lines.filter(([s]) => keys(s).length).map(([s, label]) => <li key={s}>{label}: {keys(s).join(", ")}</li>)}
          </ul>
        </details>
      )}
      {start.isError && <p className="error-text" role="alert">{errorDetail(start.error)}</p>}
    </div>
  );
}

/** "Record date … · cutoff … · ready by …" and, for people who may write, the form that sets them. */
function Dates({ meeting, canWrite }: { meeting: MeetingDetail; canWrite: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [record, setRecord] = useState("");
  const [cutoff, setCutoff] = useState("");
  const [tz, setTz] = useState("");
  const save = useMutation({
    mutationFn: () => votesApi.setDates(meeting.meeting_id, { record_date: record || null, cutoff_at: cutoff ? `${cutoff}:00Z` : null, market_tz: tz.trim() || null }),
    onSuccess: (updated) => {
      qc.setQueryData(voteKeys.meeting(meeting.meeting_id), updated);
      void qc.invalidateQueries({ queryKey: voteKeys.meetings });
      setOpen(false);
    },
  });
  const edit = () => {
    setRecord(meeting.record_date ?? "");
    setCutoff(localInput(meeting.cutoff_at));
    setTz(meeting.market_tz ?? "");
    setOpen(true);
  };
  return (
    <div className="pb-dates">
      <p className="muted">
        {datesLine(meeting)}
        {canWrite && !open && <> · <button type="button" className="link-button" onClick={edit}>Set dates</button></>}
      </p>
      {open && (
        <div className="pb-dateform">
          <label>Record date <input type="date" value={record} onChange={(e) => setRecord(e.target.value)} /></label>
          <label>Cutoff (UTC) <input type="datetime-local" value={cutoff} onChange={(e) => setCutoff(e.target.value)} /></label>
          <label>Market time zone <input type="text" value={tz} placeholder="e.g. America/New_York" onChange={(e) => setTz(e.target.value)} /></label>
          <button type="button" disabled={save.isPending} onClick={() => save.mutate()}>Save</button>
          <button type="button" className="secondary" onClick={() => setOpen(false)}>Cancel</button>
          {save.error && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
        </div>
      )}
    </div>
  );
}

/** A CSV of the selected meeting, fetched with the signed-in token and saved as a file. */
function ExportCsv({ meeting, path, label, file }: { meeting: string | null; path: "export.csv" | "export-split.csv"; label: string; file: string }) {
  const [error, setError] = useState<string | null>(null);
  const download = () => votesApi.exportText(path, meeting!).then((text) => { saveText(text, "text/csv", `${file}-${meeting}.csv`); setError(null); }, (e: Error) => setError(e.message));
  return (
    <>
      <button type="button" className="secondary" disabled={!meeting} onClick={() => void download()}>{label}</button>
      {error && <span className="error-text" role="alert">{error}</span>}
    </>
  );
}
