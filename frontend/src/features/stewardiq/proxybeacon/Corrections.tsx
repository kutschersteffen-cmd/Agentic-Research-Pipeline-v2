import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { EmptyCard } from "../../../components/EmptyCard";
import { HOUSE_DRAFT, policiesApi, policyKeys, policyPath } from "./policies";
import { CAUSE, CAUSES, nItems, reviewKeys, reviewsApi, STATUS, subjectName, type Cause, type Correction } from "./reviews";
import { dateText, errorDetail } from "./votes";
import { VoteWord } from "./VoteWord";
import { LoadError } from "../../../components/LoadError";
import { lastError } from "../../../lib/storing";

/** `#/proxybeacon/corrections`: every corrected recommendation, what it would change and where it goes next. */
export function Corrections() {
  const list = useQuery({ queryKey: reviewKeys.corrections, queryFn: reviewsApi.corrections });
  const [cause, setCause] = useState<Cause | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const pick = useRowPick();
  const open = list.data?.find((c) => c.item_id === picked) ?? null;
  const selection = useMemo<PanelSelection | null>(
    () => (open ? { title: "Correction", detail: open.description ?? undefined, panes: [{ id: "correction", label: "Correction", content: <Detail correction={open} /> }], tabs: {} } : null),
    [open],
  );
  useContextSelection(selection);
  const { shown, search } = useListSearch(
    (list.data ?? []).filter((c) => !cause || c.cause === cause),
    (c) => `${c.description} ${c.company_name} ${CAUSE[c.cause!]} ${subjectName(c)} ${STATUS[c.status!]}`, "Search corrections",
  );
  if (list.isPending) return <p className="pd-state loading">Loading corrections…</p>;
  if (list.isError) return <LoadError what="The corrections" error={list.error} className="pd-state" />;
  if (list.data.length === 0) {
    return (
      <EmptyCard title="No corrections yet." text="When you correct a recommendation in Research & Ballot, it appears here with its reason. From here a wrong fact goes back to Argus, and a rule that does not fit goes into a policy draft.">
        <a className="button-link" href="#/proxybeacon/research">Research & Ballot</a>
      </EmptyCard>
    );
  }
  const unused = list.data.filter((c) => c.status === "new").length;
  const causes = CAUSES.filter((c) => list.data.some((x) => x.cause === c));
  return (
    <>
      <p className="pd-say">{list.data.length} {list.data.length === 1 ? "correction" : "corrections"}, {unused} not used yet.</p>
      <p className="pd-lead">Every correction improves the approach. A wrong or missing fact goes back to Argus, a rule that does not fit is a reason to change the policy.</p>
      <div className="chips" role="group" aria-label="What was wrong">
        <button type="button" className="secondary" aria-pressed={cause === null} onClick={() => setCause(null)}>All</button>
        {causes.map((c) => <button key={c} type="button" className="secondary" aria-pressed={cause === c} onClick={() => setCause(c)}>{CAUSE[c]}</button>)}
      </div>
      {search}
      <div className="pd-scroll scroll-box" tabIndex={0} role="region" aria-label="Corrections">
        <table className="pd-table pd-big">
          <thead><tr><th>Item</th><th>Policy said</th><th>Corrected to</th><th>What was wrong</th><th className="pd-n">Would change</th><th>Status</th></tr></thead>
          <tbody>
            {shown.map((c) => (
              <tr key={c.item_id} data-row aria-selected={c.item_id === picked} onClick={() => pick(c.item_id === picked, () => setPicked(c.item_id), () => setPicked(null))}>
                <td><button type="button" className="pd-pick"><strong>{c.description}</strong></button><span className="pd-quiet pd-line">{c.company_name}</span></td>
                <td><VoteWord direction={c.policy_direction} /></td>
                <td><VoteWord direction={c.direction} /></td>
                <td>{CAUSE[c.cause!]}<span className="pd-quiet pd-line">{subjectName(c)}</span></td>
                <td className="pd-n">{c.would_change == null ? "–" : nItems(c.would_change)}</td>
                <td>{STATUS[c.status!]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="pd-under">“Would change” counts the items with finished research whose recommendation would be different.</p>
    </>
  );
}

function Detail({ correction: c }: { correction: Correction }) {
  const qc = useQueryClient();
  const me = useMe();
  const send = useMutation({ mutationFn: () => reviewsApi.send(c.item_id), onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] }) });
  const navigate = useNavigate();
  const toDraft = useMutation({
    mutationFn: () => policiesApi.draft(c.item_id),
    onSuccess: async () => {
      void qc.invalidateQueries({ queryKey: ["stewardiq", "vote"] });
      const draft = (await qc.fetchQuery({ queryKey: policyKeys.list, queryFn: policiesApi.list })).find((p) => p.name === HOUSE_DRAFT);
      if (draft) navigate(policyPath(draft.version));
    },
  });
  const mayUse = me != null && me.role !== "viewer" && c.status === "new";
  const canSend = mayUse && (c.cause === "fact_wrong" || c.cause === "fact_missing");
  const canDraft = mayUse && (c.cause === "rule_misfit" || c.cause === "rule_missing");
  const error = lastError(send, toDraft);
  const subject = subjectName(c);
  return (
    <div className="pd-detail">
      <p className="pd-quiet">{c.company_name}{c.meeting_date && `, ${dateText(c.meeting_date)}`}</p>
      <dl>
        <div><dt>Policy said</dt><dd><VoteWord direction={c.policy_direction} /></dd></div>
        <div><dt>Corrected to</dt><dd><VoteWord direction={c.direction} /></dd></div>
        {c.now && c.now !== c.policy_direction && <div><dt>Policy says now</dt><dd><VoteWord direction={c.now} /></dd></div>}
      </dl>
      <p className="pd-quiet">{CAUSE[c.cause!]}{subject && `: ${subject}`}</p>
      <p>{c.reason}</p>
      <p className="pd-quiet">{c.by}, {dateText(c.at)}</p>
      <Effect correction={c} />
      <div className="pd-dockrow">
        {canSend && <button type="button" disabled={send.isPending} aria-busy={send.isPending} onClick={() => send.mutate()}>Send to Argus</button>}
        {canDraft && <button type="button" disabled={toDraft.isPending} aria-busy={toDraft.isPending} onClick={() => toDraft.mutate()}>Add to a policy draft</button>}
        {c.status !== "new" && <span className="pd-quiet">{STATUS[c.status!]}</span>}
        <a className="button-link secondary" href={`#/proxybeacon?meeting=${encodeURIComponent(c.meeting_id)}&item=${encodeURIComponent(c.item_id)}`}>Open item</a>
      </div>
      {error && <p className="error-text" role="alert">{errorDetail(error)}</p>}
    </div>
  );
}

function Effect({ correction: c }: { correction: Correction }) {
  if (c.would_change == null) return <p className="pd-quiet">The effect is not known before a person decides how to use this correction.</p>;
  if (c.would_change === 0) return <p className="pd-quiet">No other item changes.</p>;
  return (
    <>
      <h3>What would change</h3>
      <table className="pd-table">
        <thead><tr><th>Item</th><th>Before</th><th>After</th></tr></thead>
        <tbody>{c.changes.map((x) => <tr key={x.item_id}><td>{x.description}<span className="pd-quiet pd-line">{x.company_name}</span></td><td><VoteWord direction={x.from} /></td><td><VoteWord direction={x.to} /></td></tr>)}</tbody>
      </table>
      {c.would_change > c.changes.length && <p className="pd-under">The first {c.changes.length} of {nItems(c.would_change)}.</p>}
    </>
  );
}
