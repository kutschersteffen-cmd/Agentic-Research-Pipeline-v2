import { useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { needsOther } from "../../../lib/reviewKeys";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { sentence } from "./guidelines";
import { dateText, errorDetail, voteKeys, votesApi, type ClientException, type Position } from "./votes";
import { LoadError } from "../../../components/LoadError";

const DIRECTIONS = ["for", "against", "abstain"] as const;
const NOTE_MIN = 20;

/** "Client mandates and split voting" on Policy and backtest: each client mandate's voting rules, and what each mandate votes per item of a meeting. */
export function Mandates({ positions, titles, meetingParam }: { positions: Position[]; titles: Map<string, string>; meetingParam: string | null }) {
  const mandates = useQuery({ queryKey: voteKeys.mandates, queryFn: votesApi.mandates });
  const summary = useQuery({ queryKey: voteKeys.splitSummary, queryFn: votesApi.splitSummary });
  const list = mandates.data ?? [];
  const rules = useQueries({ queries: list.map((m) => ({ queryKey: voteKeys.rules(m.mandate_id), queryFn: () => votesApi.votingRules(m.mandate_id) })) });
  const [adding, setAdding] = useState<string | null>(null);
  const withRules = list.map((m, n) => ({ ...m, rules: rules[n]?.data ?? [] }));
  const { shown, search } = useListSearch(withRules, (m) => m.label, "Search mandates");
  const rows = withRules.filter((m) => shown.includes(m) || m.mandate_id === adding); // a rule someone is typing stays, whatever the search says
  const me = useMe();
  const canWrite = me != null && me.role !== "viewer";
  const title = (id: string | null) => (id && titles.get(id)) || id || "";
  return (
    <section aria-label="Client mandates and split voting">
      <h2>Client mandates and split voting</h2>
      {mandates.isError && <LoadError what="The mandates" error={mandates.error} />}
      {mandates.isSuccess && list.length === 0 && <p className="muted">No client mandates yet. Tag a portfolio with client:&lt;id&gt; to add one.</p>}
      {search}
      {list.length > 0 && (
        <div className="table-wrap scroll-box" tabIndex={0} role="region" aria-label="Client mandates">
          <table className="pb-table pb-mandates phone-rows">
            <thead><tr><th>Mandate</th><th>Voting rules</th><th>Split items</th><th /></tr></thead>
            <tbody>
              {rows.map((m) => {
                const adopted = m.rules.filter((e) => e.decision === "adopt");
                const pending = m.rules.filter((e) => e.decision === "pending");
                return (
                  <MandateRows key={m.mandate_id} label={m.label} mandateId={m.mandate_id} open={adding === m.mandate_id} canAdd={canWrite} positions={positions} titles={titles}
                    splitItems={summary.data?.mandates.find((x) => x.mandate_id === m.mandate_id)?.split_items ?? 0}
                    adopted={adopted.map((e) => `${title(e.theme)}: ${sentence(e.vote_direction ?? "")}`)} pending={pending} onToggle={() => setAdding(adding === m.mandate_id ? null : m.mandate_id)} />
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <SplitMatrix meetingParam={meetingParam} />
    </section>
  );
}

function MandateRows({ label, mandateId, open, canAdd, positions, titles, splitItems, adopted, pending, onToggle }: {
  label: string; mandateId: string; open: boolean; canAdd: boolean; positions: Position[]; titles: Map<string, string>; splitItems: number;
  adopted: string[]; pending: ClientException[]; onToggle: () => void;
}) {
  return (
    <tr>
      <td data-name>{label}</td>
      <td data-label="Voting rules">
        {adopted.length > 0 ? adopted.join("; ") : "House guidelines"}
        {pending.map((e) => <PendingRule key={e.exception_id} rule={e} mandateId={mandateId} title={titles.get(e.theme ?? "") ?? e.theme ?? ""} />)}
        {open && <AddRule mandateId={mandateId} positions={positions} titles={titles} onDone={onToggle} />}
      </td>
      <td data-label="Split items">{splitItems}</td>
      <td data-do>{canAdd && <button type="button" className="secondary" aria-expanded={open} onClick={onToggle}>Add voting rule</button>}</td>
    </tr>
  );
}

/** A rule that waits for a second person; an approver other than its author adopts or declines it. */
function PendingRule({ rule, mandateId, title }: { rule: ClientException; mandateId: string; title: string }) {
  const me = useMe();
  const qc = useQueryClient();
  const decide = useMutation({
    mutationFn: (decision: "adopt" | "decline") => votesApi.decideVotingRule(mandateId, rule.exception_id, decision),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }),
  });
  const mayDecide = me?.role === "approver" && !needsOther(me, [rule.created_by]);
  return (
    <div className="pb-pending">
      <span>{title}: {sentence(rule.vote_direction ?? "")}</span> <span className="pb-amber">{me?.approves_own ? "Waiting for your decision" : "Waiting for a second person"}</span>
      {mayDecide && (
        <span className="pb-buttons">
          <button type="button" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("adopt")}>Adopt</button>
          <button type="button" className="secondary" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate("decline")}>Decline</button>
        </span>
      )}
      {decide.error && <span className="error-text" role="alert">{errorDetail(decide.error)}</span>}
    </div>
  );
}

function AddRule({ mandateId, positions, titles, onDone }: { mandateId: string; positions: Position[]; titles: Map<string, string>; onDone: () => void }) {
  const qc = useQueryClient();
  const [theme, setTheme] = useState(positions[0]?.issue_id ?? "");
  const [direction, setDirection] = useState<string>(DIRECTIONS[0]);
  const [note, setNote] = useState("");
  const add = useMutation({
    mutationFn: () => votesApi.addVotingRule(mandateId, { theme, vote_direction: direction, note: note.trim() }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: voteKeys.rules(mandateId) }); onDone(); },
  });
  return (
    <div className="pb-classform">
      <label>Position<select value={theme} onChange={(e) => setTheme(e.target.value)}>
        {positions.map((p) => <option key={p.issue_id} value={p.issue_id}>{titles.get(p.issue_id) ?? p.issue_id}</option>)}
      </select></label>
      <label>Direction<select value={direction} onChange={(e) => setDirection(e.target.value)}>{DIRECTIONS.map((d) => <option key={d} value={d}>{d}</option>)}</select></label>
      <label>Note<textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="pb-buttons">
        <button type="button" disabled={note.trim().length < NOTE_MIN || add.isPending} aria-busy={add.isPending} onClick={() => add.mutate()}>Add rule</button>
        <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      </div>
      {add.error && <p className="error-text" role="alert">{errorDetail(add.error)}</p>}
    </div>
  );
}

/** What the house and each client mandate vote on every item of one meeting; a cell that differs from House carries an amber dot. */
function SplitMatrix({ meetingParam }: { meetingParam: string | null }) {
  const open = useQuery({ queryKey: voteKeys.meetings, queryFn: votesApi.meetings });
  const [picked, setPicked] = useState<string | null>(null);
  const rows = open.data ?? [];
  const newest = [...rows].sort((a, b) => (b.meeting_date ?? "").localeCompare(a.meeting_date ?? ""))[0]?.meeting_id ?? null;
  const id = picked ?? meetingParam ?? newest;
  const named = useQuery({ queryKey: voteKeys.meeting(id ?? ""), queryFn: () => votesApi.meeting(id!), enabled: id !== null });
  const matrix = useQuery({ queryKey: voteKeys.split(id ?? ""), queryFn: () => votesApi.split(id!), enabled: id !== null });
  const options = rows.map((m) => ({ id: m.meeting_id, text: `${m.company_name ?? m.meeting_id}${m.meeting_date ? ` · ${dateText(m.meeting_date)}` : ""}` }));
  if (named.data && !rows.some((m) => m.meeting_id === named.data.meeting_id))
    options.unshift({ id: named.data.meeting_id, text: `${named.data.company_name ?? named.data.meeting_id}${named.data.meeting_date ? ` · ${dateText(named.data.meeting_date)}` : ""}` });
  const description = new Map((named.data?.items ?? []).map((i) => [i.item_id, i.description ?? ""]));
  return (
    <div className="pb-split">
      <div className="pb-field">
        <label htmlFor="pb-split-meeting">Meeting</label>
        <select id="pb-split-meeting" value={id ?? ""} disabled={options.length === 0} onChange={(e) => setPicked(e.target.value)}>
          {id === null && <option value="">No open meeting</option>}
          {options.map((o) => <option key={o.id} value={o.id}>{o.text}</option>)}
        </select>
      </div>
      {matrix.isError && <p className="error-text" role="alert">{errorDetail(matrix.error)}</p>}
      {matrix.data && (
        <div className="table-wrap scroll-box" tabIndex={0} role="region" aria-label="Split decisions of the meeting">
          <table className="pb-table" aria-label="Split decisions">
            <thead><tr><th>Item</th><th>House</th>{matrix.data.mandates.map((m) => <th key={m.mandate_id}>{m.label}</th>)}</tr></thead>
            <tbody>
              {matrix.data.items.map((i) => (
                <tr key={i.item_id}>
                  <td title={description.get(i.item_id)}>{i.item_number}</td>
                  <td className="pb-dir">{i.house}</td>
                  {matrix.data.mandates.map((m) => {
                    const d = i.directions[m.mandate_id];
                    return <td key={m.mandate_id} className="pb-dir">{d !== i.house ? <span className="pb-amber"><i className="pb-dot" aria-hidden="true" />{d}</span> : d}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {matrix.data && matrix.data.items.length === 0 && <p className="muted">This meeting has no recommendations yet.</p>}
    </div>
  );
}
