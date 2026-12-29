import { OriginalLink } from "../../../../components/OriginalPage";
import "./proxy.css";
import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { activatable } from "../../../../lib/activatable";
import { projectHref } from "../../../../lib/argusProjects";
import { useContextSelection, type PanelSelection } from "../../../../lib/contextPanel";
import { useOpenPanel } from "../../../../lib/useOpenPanel";
import { ArgusReview } from "../../../../pages/ArgusReview";
import type { Project, S } from "../../../../types";
import { ROLES } from "../../../stewardiq/proxybeacon/guidelines";
import { factName } from "../../../stewardiq/proxybeacon/reviews";
import { errorDetail, votesApi } from "../../../stewardiq/proxybeacon/votes";
import { SearchList } from "../SearchList";
import { useCanEdit } from "../useCanEdit";
import { PROXY, count, factsHref, itemName, meetingApi, meetingHref, meetingQuery, meetingsQuery, missingOf, useMeetingsChanged, type MeetingPage } from "./meetings";
import { Icon } from "../../../../components/Icon";
import { LoadError } from "../../../../components/LoadError";

type Missing = ReturnType<typeof missingOf>[number];
type Entry = S["FactEntry"];

const itemsText = (row: Missing) => `${row.items.length === 1 ? "Item" : "Items"} ${row.items.map((l) => l.item.item_number ?? "?").join(", ")}`;

function ValueField({ entry, value, onChange }: { entry: Entry; value: string; onChange: (v: string) => void }) {
  if (entry.type === "bool") {
    return (
      <fieldset className="aprj-choice pxu-directions">
        <legend>Your value</legend>
        {[["true", "Yes"], ["false", "No"]].map(([v, label]) => <label key={v}><input type="radio" name="value" checked={value === v} onChange={() => onChange(v)} />{label}</label>)}
      </fieldset>
    );
  }
  if (entry.key === "roles") {
    return <label className="field-label">Your value<select value={value} onChange={(e) => onChange(e.target.value)}><option value="">Choose a role</option>{ROLES.map((r) => <option key={r} value={r}>{r.replaceAll("_", " ")}</option>)}<option value="none">none of these</option></select></label>;
  }
  return <label className="field-label">Your value{entry.unit ? ` (${entry.unit})` : ""}<input type={entry.type === "number" ? "number" : "text"} step="any" value={value} onChange={(e) => onChange(e.target.value)} /></label>;
}

const valueOf = (entry: Entry, value: string) =>
  entry.type === "bool" ? { value_bool: value === "true" } : entry.type === "number" ? { value_num: Number(value) } : { value_text: value };

/** A missing fact, read by a person: the value, its page and the passage that says it. */
function FactForm({ page, row, entry }: { page: MeetingPage; row: Missing; entry: Entry }) {
  const changed = useMeetingsChanged();
  const [value, setValue] = useState("");
  const [at, setAt] = useState("");
  const [year, setYear] = useState("");
  const [quote, setQuote] = useState("");
  const save = useMutation({
    mutationFn: () => meetingApi.addFact(page.meeting_id, {
      ...row.fact, ...valueOf(entry, value), page: at ? Number(at) : null, quote, document_id: page.document?.document_id, fiscal_period: entry.period_field ? `FY${year}` : null,
    }),
    onSuccess: () => changed(),
  });
  const complete = value !== "" && quote.trim() !== "" && (!entry.period_field || /^\d{4}$/.test(year));
  return (
    <form className="pxu-form" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <ValueField entry={entry} value={value} onChange={setValue} />
      {entry.period_field && <label className="field-label">Fiscal year<input inputMode="numeric" maxLength={4} value={year} onChange={(e) => setYear(e.target.value)} /></label>}
      <label className="field-label">Page<input type="number" min={1} value={at} onChange={(e) => setAt(e.target.value)} /></label>
      <label className="field-label">Passage<textarea rows={4} value={quote} onChange={(e) => setQuote(e.target.value)} /></label>
      <p className="muted">Copy the passage word for word from the filing.</p>
      {save.isError && <p className="error-text" role="alert">{errorDetail(save.error)}</p>}
      <div className="row-actions"><button type="submit" className="primary-button" disabled={!complete || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button></div>
    </form>
  );
}

function FactPanel({ page, row, entry }: { page: MeetingPage; row: Missing; entry: Entry | undefined }) {
  const canEdit = useCanEdit();
  const filing = page.document;
  return (
    <div className="pxu-panel">
      {filing && <p>{filing.title}{filing.source_url && <> <OriginalLink title={filing.title ?? "Filing"} src={filing.source_url}>Open the filing</OriginalLink></>}</p>}
      {canEdit && entry && <FactForm page={page} row={row} entry={entry} />}
      <section>
        <h3 className="aprj-sub">Not in the filing?</h3>
        <ul className="pxu-plain">{row.items.map((l) => <li key={l.item.item_id}><a href={meetingHref(page.meeting_id, l.item.item_id)}>{canEdit ? `Decide item ${l.item.item_number} by hand` : `Item ${l.item.item_number}`}</a> <span className="muted">{itemName(l)}</span></li>)}</ul>
      </section>
    </div>
  );
}

/** The missing facts of one meeting; after a decision the next one is picked. */
function MissingFacts({ page }: { page: MeetingPage }) {
  const catalogue = useQuery({ queryKey: ["stewardiq", "rules-facts"], queryFn: votesApi.rulesFacts, staleTime: Infinity });
  const rows = useMemo(() => missingOf(page), [page]);
  const [picked, setPicked] = useState<string | null>(null);
  const row = rows.find((r) => r.key === picked) ?? rows[0];
  const entry = catalogue.data?.find((e) => e.key === row?.fact.fact_key);
  const showPanel = useOpenPanel(!!row, undefined, true);
  const selection = useMemo<PanelSelection | null>(() => (row ? {
    title: factName(row.fact.fact_key), detail: row.fact.director_name ?? page.company, tabs: {},
    panes: [{ id: "fact", label: "Fact", content: <FactPanel key={row.key} page={page} row={row} entry={entry} /> }],
  } : null), [page, row, entry]);
  useContextSelection(selection);

  if (!row) return <p className="scr-empty">No fact is missing for this meeting. <a href={meetingHref(page.meeting_id)}>Open the meeting</a></p>;
  return (
    <SearchList label="Missing facts" items={rows} text={(r) => `${factName(r.fact.fact_key)} ${r.fact.director_name ?? ""}`}>
      {(shown) => (
        <table className="plain-table">
          <thead><tr><th scope="col">Fact</th><th scope="col">Who or what</th><th scope="col" className="aprj-wide-only">Found</th><th scope="col">Holds up</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.key} className="clickable-row" aria-current={r === row || undefined} {...activatable(() => { setPicked(r.key); showPanel(); })}>
                <td className="pxu-wrap"><strong>{factName(r.fact.fact_key)}</strong></td><td className="pxu-wrap">{r.fact.director_name ?? "Company"}</td>
                <td className="aprj-wide-only"><span data-need="true">Not found</span></td><td>{itemsText(r)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </SearchList>
  );
}

function MeetingFacts({ id }: { id: string }) {
  const meeting = useQuery(meetingQuery(id));
  if (meeting.isError) return <LoadError what="The meeting" error={meeting.error} />;
  if (!meeting.data) return <p className="muted loading" role="status">Loading…</p>;
  const page = meeting.data;
  return (
    <>
      <p className="aprj-back"><a href={meetingHref(id)}>← {page.company}</a><span data-need={page.facts_missing > 0 || undefined}>{count(page.facts_missing, "fact")} to decide</span></p>
      <MissingFacts page={page} />
    </>
  );
}

/** The meetings that wait for facts; with none, what to do instead. */
function WaitingMeetings() {
  const meetings = useQuery(meetingsQuery());
  if (meetings.isError) return <LoadError what="The meetings" error={meetings.error} />;
  if (!meetings.data) return <p className="muted loading" role="status">Loading…</p>;
  const waiting = meetings.data.filter((m) => m.facts_missing > 0);
  if (waiting.length === 0) return <p className="scr-empty">No fact of the coming meetings waits for you. <a href={projectHref(PROXY)}>Back to the overview</a></p>;
  if (waiting.length === 1) return <MeetingFacts id={waiting[0].meeting_id} />;
  return (
    <SearchList label="Meetings with missing facts" items={waiting} text={(m) => m.company}>
      {(shown) => <ul className="pxu-plain">{shown.map((m) => <li key={m.meeting_id}><a href={factsHref(m.meeting_id)}>{m.company}</a> <span data-need="true">{count(m.facts_missing, "fact")} to decide</span></li>)}</ul>}
    </SearchList>
  );
}

/** `#/argus/projects/proxy-usa/review[/<meeting id>]`: the facts the guidelines lack, and the open values of the project's own runs. */
export function ProxyReview({ project, page, search }: { project: Project; page: string | undefined; search: string }) {
  const ofRuns = new URLSearchParams(search).get("of") === "runs";
  return (
    <div className="aprj-body">
      <nav className="pxu-lists" aria-label="Review of">
        <a href={projectHref(PROXY, "review")} aria-current={ofRuns ? undefined : "page"}>Facts for meetings</a>
        <a href={`${projectHref(PROXY, "review")}?of=runs`} aria-current={ofRuns ? "page" : undefined}>Values of runs</a>
      </nav>
      {ofRuns ? <ArgusReview runId={null} itemKey={null} project={project} /> : page ? <MeetingFacts key={page} id={page} /> : <WaitingMeetings />}
    </div>
  );
}
