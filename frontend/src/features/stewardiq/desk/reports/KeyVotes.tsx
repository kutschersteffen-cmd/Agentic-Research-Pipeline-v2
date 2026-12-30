import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { SidePanel } from "../../../../components/workbench/SidePanel";
import { detailOf } from "../../../../lib/board";
import { dayMonth } from "../../../../lib/issuer360";
import { useDebounced } from "../../../../lib/useDebounced";
import type { S } from "../../../../types";
import { votingApi, votingKeys } from "../../voting/api";
import { OWN } from "../../voting/cube";
import { VOTES } from "../../voting/names";
import { send } from "./api";
import type { Code, Report } from "./reports";
import type { Change } from "./ReportSection";

type KeyVote = S["KeyVote"];
const MOST = 10; // the server takes no more
const FOUND = 30;
const DELAY_MS = 250;
const RESULTS: Record<NonNullable<KeyVote["result"]>, string> = { passed: "Passed", not_passed: "Not passed", withdrawn: "Withdrawn" };
const PROPONENTS: Record<string, string> = { issuer: "the management", shareholder: "shareholders" };
const nameOf = (vote: string | null) => (vote && VOTES[vote]) || vote || "—";
const chosen = (code: Code): KeyVote[] => code.key_votes.map(({ item_id, result }) => ({ item_id, result }));

/** The votes the report names: what was voted on, how we voted and why; a person says how each one ended. */
export function KeyVotes({ report, code, change, onAdd }: { report: Report; code: Code; change?: Change; /** Left out where they are only read. */ onAdd?: () => void }) {
  const store = (key_votes: KeyVote[]) => change?.mutate(() => send.change(report, { key_votes }));
  const votes = code.key_votes;
  return (
    <>
      {votes.length > 0 && (
        <ul className="uk-votes">
          {votes.map((v) => (
            <li key={v.item_id}>
              <b>{v.company}{v.day && `, ${dayMonth(v.day)}`}</b>
              <span>{v.item}</span>
              <small>Proposed by {PROPONENTS[v.proponent] ?? "others"}</small>
              <span>We voted: {nameOf(v.vote)}{v.against_management && ". Management recommended otherwise."}</span>
              {v.reason && <p className={onAdd && "uk-reason"} title={onAdd && v.reason}>{v.reason}</p>}
              {onAdd ? (
                <span className="wg-actions">
                  <label>Result
                    <select aria-label={`Result: ${v.company}, ${v.item}`} value={v.result ?? ""} disabled={change?.isPending} onChange={(e) => store(chosen(code).map((k) => (k.item_id === v.item_id ? { ...k, result: (e.target.value || null) as KeyVote["result"] } : k)))}>
                      <option value="">Not said yet</option>
                      {Object.entries(RESULTS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                    </select>
                  </label>
                  <button type="button" className="link-button" disabled={change?.isPending} aria-label={`Remove the vote at ${v.company}, ${v.item}`} onClick={() => store(chosen(code).filter((k) => k.item_id !== v.item_id))}>Remove</button>
                </span>
              ) : <span>Result: {v.result ? RESULTS[v.result] : <span className="dk-amber">Not said yet</span>}</span>}
            </li>
          ))}
        </ul>
      )}
      {onAdd && <button type="button" className="wg-button" disabled={votes.length >= MOST} onClick={onAdd}><Icon name="Add" />Add a key vote</button>}
    </>
  );
}

/** Our own votes of the year, those against management before anything is searched. */
export function AddKeyVote({ report, code, change, onClose }: { report: Report; code: Code; change: Change; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), DELAY_MS);
  const filters = { year: [String(report.year)], source: [OWN], ...(q ? { q } : { against_only: true }) };
  const found = useQuery({ queryKey: votingKeys.lines(filters, { limit: FOUND }), queryFn: () => votingApi.lines(filters, { limit: FOUND }) });
  const picked = chosen(code);
  const lines = found.data?.items.filter((l) => l.vote && l.vote !== "do_not_vote" && !picked.some((k) => k.item_id === l.item_id));
  const full = picked.length >= MOST;
  return (
    <SidePanel title="Add a key vote" tab="Votes" onClose={onClose}>
      <div className="dk-profile">
        <div className="list-search"><input type="search" aria-label="Search our votes" placeholder="Company, item or reason" value={typed} onChange={(e) => setTyped(e.target.value)} /></div>
        <p className="muted">{full ? `The report names at most ${MOST} votes.` : q ? `Our votes of ${report.year}` : `Our votes against management in ${report.year}`}</p>
        {found.isError && <p className="error-text" role="alert">{detailOf(found.error)}</p>}
        {!lines && !found.isError && <p className="wg-note loading" role="status">Loading votes…</p>}
        {lines?.length === 0 && <p className="muted">Nothing matches.</p>}
        <ul className="fg-kinds">
          {lines?.map((l) => (
            <li key={l.item_id}>
              <span>{l.company}<small className="uk-vote">{l.issue}</small><small className="uk-vote">{[l.meeting_date && dayMonth(l.meeting_date), nameOf(l.vote)].filter(Boolean).join(", ")}</small></span>
              <button type="button" className="wg-button" disabled={full || change.isPending} aria-label={`Add the vote at ${l.company}: ${l.issue}`} onClick={() => change.mutate(() => send.change(report, { key_votes: [...picked, { item_id: l.item_id, result: null }] }))}>Add</button>
            </li>
          ))}
        </ul>
      </div>
    </SidePanel>
  );
}
