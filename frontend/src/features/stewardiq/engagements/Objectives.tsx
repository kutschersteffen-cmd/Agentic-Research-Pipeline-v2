import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { EngagementIssuePanel } from "../../../components/EngagementIssuePanel";
import { DotStepper } from "../../../components/workbench/DotStepper";
import { useContextSelection, useRowPick, useShowPanel, type PanelSelection } from "../../../lib/contextPanel";
import { useListSearch } from "../../../lib/useListSearch";
import { useMe } from "../../../lib/reviewer";
import type { EngagementRecord, WorklistRow } from "../../../types";
import { errorDetail } from "../proxybeacon/votes";
import { engagementKeys } from "./api";
import { STAGES } from "../../../lib/stewardCockpit";
import { closedIssues, closedMonth, engageNext, issueLine, lastContact, nextMeeting, openIssues, recentCalls, type IssueRef } from "../../../lib/engagements";

/** `#/engagements`: the open issues, the calls logged on them, who to engage next and the closed objectives. */
export function Objectives({ records, focus }: { records: EngagementRecord[]; focus?: URLSearchParams }) {
  const qc = useQueryClient();
  const [picked, setPicked] = useState<{ companyId: string; issueId: string } | null>(() => {
    const companyId = focus?.get("company"), issueId = focus?.get("issue");
    return companyId && issueId ? { companyId, issueId } : null;
  });
  const pick = useRowPick();
  const showPanel = useShowPanel();
  const focusIssue = focus?.get("issue");
  useEffect(() => { if (focusIssue) showPanel(); }, [focusIssue, showPanel]); // a link to an issue opens its panel, which starts closed
  const open = useMemo(() => openIssues(records), [records]); // stable: the panel selection below depends on it
  const closed = useMemo(() => closedIssues(records), [records]);
  const calls = recentCalls(records);
  const issueText = (r: IssueRef) => `${r.record.name} ${r.issue.theme.replace(/_/g, " ")} ${issueLine(r.issue)} ${r.issue.status}`;
  const openList = useListSearch(open, issueText, "Search open issues");
  const callList = useListSearch(calls, (c) => `${c.day} ${c.head} ${c.summary} ${c.loggedBy ?? ""}`, "Search calls");
  const closedList = useListSearch(closed, issueText, "Search closed objectives");
  const sel = picked && [...open, ...closed].find((r) => r.record.company_id === picked.companyId && r.issue.issue_id === picked.issueId);
  // The open issue's stage, log and the actions on it are in the context panel's Engagement tab (spec research-workbench, slice 7).
  const selection = useMemo<PanelSelection | null>(() => {
    if (!sel) return null;
    const at = STAGES.findIndex(([id]) => id === sel.issue.milestone_stage);
    return {
      title: `${sel.record.name}: ${sel.issue.theme}`,
      detail: issueLine(sel.issue),
      panes: [{
        id: "engagement",
        label: "Engagement",
        content: (
          <>
            <DotStepper steps={STAGES.map(([, label], i) => ({ label, state: i < at ? "done" : i === at ? "now" : "wait" }))} />
            <EngagementIssuePanel
              key={sel.issue.issue_id}
              record={sel.record}
              issue={sel.issue}
              onUpdated={(rec) => qc.setQueryData(engagementKeys.records, (old: EngagementRecord[] = []) => old.map((o) => (o.company_id === rec.company_id ? rec : o)))}
              onClose={() => setPicked(null)}
            />
          </>
        ),
      }],
      tabs: {},
      clearOnEscape: () => setPicked(null),
    };
  }, [sel, qc]);
  useContextSelection(selection);

  return (
    <>
      <section aria-labelledby="eng-open">
        <h2 id="eng-open">Open issues ({open.length})</h2>
        {open.length === 0 && <p className="muted">None yet.</p>}
        {openList.search}
        {open.length > 0 && (
          <div className="scroll-box"><table className="eng-table">
            <thead><tr><th>Company</th><th>Theme</th><th>Stage</th><th>Last contact</th><th>Status</th></tr></thead>
            <tbody>
              {openList.shown.map((r) => {
                const on = sel === r;
                const contact = lastContact(r.issue);
                return (
                  <tr key={`${r.record.company_id}/${r.issue.issue_id}`} data-row aria-selected={on} onClick={() => pick(on, () => setPicked({ companyId: r.record.company_id, issueId: r.issue.issue_id }), () => setPicked(null))}>
                    <td><button type="button" className="eng-issue" aria-expanded={on} aria-label={`${r.record.name}: ${r.issue.theme}`}>{r.record.name}</button></td>
                    <td>{r.issue.theme.replace(/_/g, " ")}</td>
                    <td className="muted">{issueLine(r.issue)}</td>
                    <td className="muted">{contact ?? "–"}</td>
                    <td className={r.issue.status === "stalled" ? "eng-amber" : undefined}>{r.issue.status}</td>
                  </tr>
                );
              })}
            </tbody>
          </table></div>
        )}
      </section>

      <section aria-labelledby="eng-calls">
        <h2 id="eng-calls">Post-call documentation</h2>
        {calls.length === 0 && <p className="muted">None yet.</p>}
        {callList.search}
        <ul className="eng-rows">
          {callList.shown.map((c) => (
            <li key={c.key} className="eng-call">
              <span className="muted">{c.day}</span>
              <span>
                <b>{c.head}</b>
                <span><span className="eng-inline">{c.summary}</span>{c.loggedBy && <span className="eng-inline"> Logged by {c.loggedBy}.</span>}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <EngageNext />

      <section aria-labelledby="eng-closed">
        <h2 id="eng-closed">Closed objectives ({closed.length})</h2>
        {closed.length === 0 && <p className="muted">None yet.</p>}
        {closedList.search}
        <ul className="eng-rows">
          {closedList.shown.map((r: IssueRef) => (
            <li key={`${r.record.company_id}/${r.issue.issue_id}`} className="eng-closed">
              <span>
                <button type="button" className="eng-issue" aria-expanded={sel === r} aria-label={`${r.record.name}: ${r.issue.theme}`} onClick={() => pick(sel === r, () => setPicked({ companyId: r.record.company_id, issueId: r.issue.issue_id }), () => setPicked(null))}>{r.record.name}: {r.issue.theme}</button>
                <span>{closedMonth(r)}</span>
              </span>
              <span>{r.issue.status}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function EngageNext() {
  const canWrite = (useMe()?.role ?? "viewer") !== "viewer";
  const worklist = useQuery({ queryKey: engagementKeys.worklist, queryFn: () => api.getWorklist("house") });
  const rows = worklist.data ? engageNext(worklist.data) : [];
  const [openId, setOpenId] = useState<string | null>(null);
  const chosen = rows.find((r) => r.issuer_id === openId);

  return (
    <section aria-labelledby="eng-next">
      <h2 id="eng-next">Who to engage next</h2>
      {worklist.isError && <p className="error-text" role="alert">{errorDetail(worklist.error)}</p>}
      {worklist.isPending && <p className="muted loading" role="status">Loading…</p>}
      {worklist.data && rows.length === 0 && <p className="muted">None yet.</p>}
      {rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Company</th><th>Sector</th><th>Score</th><th>Next meeting</th>{canWrite && <th aria-label="Action" />}</tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.issuer_id}>
                  <td>{r.company}</td>
                  <td>{r.sector}</td>
                  <td>{r.score.toFixed(1)}</td>
                  <td>{nextMeeting(worklist.data!.as_of, r.next_meeting)}</td>
                  {canWrite && <td><button type="button" className="secondary" aria-expanded={openId === r.issuer_id} onClick={() => setOpenId(openId === r.issuer_id ? null : r.issuer_id)}>Open engagement</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {/* Under the table, not in it: the table scrolls sideways on a phone, the form must not. */}
      {chosen && <OpenIssue key={chosen.issuer_id} row={chosen} onDone={() => setOpenId(null)} />}
    </section>
  );
}

function OpenIssue({ row, onDone }: { row: WorklistRow; onDone: () => void }) {
  const qc = useQueryClient();
  const [theme, setTheme] = useState(row.last_topics[0] ?? "");
  const open = useMutation({
    mutationFn: () => api.openEngagementIssue(row.issuer_id, row.company, { theme: theme.trim(), sector: row.sector }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: engagementKeys.all });
      onDone();
    },
  });
  return (
    <form className="eng-form eng-open" onSubmit={(e) => { e.preventDefault(); open.mutate(); }}>
      <label>Theme for {row.company}<input value={theme} onChange={(e) => setTheme(e.target.value)} /></label>
      <button type="submit" disabled={!theme.trim() || open.isPending} aria-busy={open.isPending}>Open issue</button>
      {open.isError && <p className="error-text" role="alert">{errorDetail(open.error)}</p>}
    </form>
  );
}
