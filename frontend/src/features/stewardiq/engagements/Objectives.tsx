import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { EngagementIssuePanel } from "../../../components/EngagementIssuePanel";
import { useMe } from "../../../lib/reviewer";
import type { EngagementRecord, WorklistRow } from "../../../types";
import { errorDetail } from "../proxybeacon/votes";
import { engagementKeys } from "./api";
import { closedIssues, closedMonth, engageNext, issueLine, lastContact, nextMeeting, openIssues, recentCalls, type IssueRef } from "../../../lib/engagements";

/** `#/engagements`: the open issues, the calls logged on them, who to engage next and the closed objectives. */
export function Objectives({ records }: { records: EngagementRecord[] }) {
  const qc = useQueryClient();
  const [picked, setPicked] = useState<{ companyId: string; issueId: string } | null>(null);
  const open = openIssues(records);
  const closed = closedIssues(records);
  const calls = recentCalls(records);
  const sel = picked && open.find((r) => r.record.company_id === picked.companyId && r.issue.issue_id === picked.issueId);

  return (
    <>
      <section aria-labelledby="eng-open">
        <h2 id="eng-open">Open issues ({open.length})</h2>
        {open.length === 0 && <p className="muted">None yet.</p>}
        <ul className="eng-rows">
          {open.map((r) => {
            const on = sel === r;
            const contact = lastContact(r.issue);
            return (
              <li key={`${r.record.company_id}/${r.issue.issue_id}`}>
                <button type="button" className="eng-issue" aria-expanded={on} onClick={() => setPicked(on ? null : { companyId: r.record.company_id, issueId: r.issue.issue_id })}>
                  <span>
                    <b>{r.record.name}: {r.issue.theme}</b>
                    <span>{issueLine(r.issue)}</span>
                    {contact && <span>{contact}</span>}
                  </span>
                  <span className={r.issue.status === "stalled" ? "eng-amber" : undefined}>{r.issue.status}</span>
                </button>
                {on && (
                  <EngagementIssuePanel
                    record={r.record}
                    issue={r.issue}
                    onUpdated={(rec) => qc.setQueryData(engagementKeys.records, (old: EngagementRecord[] = []) => old.map((o) => (o.company_id === rec.company_id ? rec : o)))}
                    onClose={() => setPicked(null)}
                  />
                )}
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="eng-calls">
        <h2 id="eng-calls">Post-call documentation</h2>
        {calls.length === 0 && <p className="muted">None yet.</p>}
        <ul className="eng-rows">
          {calls.map((c) => (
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
        <ul className="eng-rows">
          {closed.map((r: IssueRef) => (
            <li key={`${r.record.company_id}/${r.issue.issue_id}`} className="eng-closed">
              <span>
                <b>{r.record.name}: {r.issue.theme}</b>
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
      {worklist.isPending && <p className="muted" role="status">Loading…</p>}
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
      <button type="submit" disabled={!theme.trim() || open.isPending}>Open issue</button>
      {open.isError && <p className="error-text" role="alert">{errorDetail(open.error)}</p>}
    </form>
  );
}
