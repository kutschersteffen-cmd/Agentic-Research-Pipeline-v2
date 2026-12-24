import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { useContextSelection, useRowPick, type PanelSelection } from "../../lib/contextPanel";
import type { BlocklistEntry, EngagementRecord, InteractionType, OutreachDraft, StyleFlag } from "../../types";
import { useMe } from "../../lib/reviewer";
import { ActorField, DataTable, Section, VersionsPanel, useActor, usePolicy, words } from "./common";
import { Icon } from "../../components/Icon";
import { apiMessage } from "../../lib/apiError";

const TAGS: InteractionType[] = ["informational", "advocacy_pressure", "other"];
const TYPES = ["letter", "email", "call", "meeting"];
const CATEGORIES = ["overclaiming", "unsupported_claim", "regulated_term", "legal_risk", "other"];

/** The text with every flagged phrase marked; the text itself is never changed. */
function FlaggedText({ text, flags }: { text: string; flags: StyleFlag[] }) {
  const parts: React.ReactNode[] = [];
  let at = 0;
  flags.forEach((f, i) => {
    if (f.start < at) return; // overlapping match: the first one is already marked
    parts.push(<Fragment key={`t${i}`}>{text.slice(at, f.start)}</Fragment>);
    parts.push(
      <mark key={`m${i}`} className="style-flag" title={`${words(f.category)}: ${f.suggestion}`}>
        {text.slice(f.start, f.end)}
      </mark>,
    );
    at = f.end;
  });
  parts.push(<Fragment key="rest">{text.slice(at)}</Fragment>);
  return <p className="draft-text">{parts}</p>;
}

function FlagList({ flags }: { flags: StyleFlag[] }) {
  if (flags.length === 0) return <p className="muted">No style flags.</p>;
  return (
    <ul className="planned-list">
      {flags.map((f, i) => (
        <li key={i}>
          <strong>{f.match}</strong> (line {f.line}, {words(f.category)}): {f.suggestion}
        </li>
      ))}
    </ul>
  );
}

/** One outreach draft in the panel's Draft tab (spec research-workbench, slice 7): its text with the flagged phrases, where it came from and, in
 * the decision box, the interaction type and the four-eyes approval. A second person approves; open style flags need a note. The API has no
 * "send back" call yet: a draft that should change is edited in place by its author and approved again. */
function DraftPane({ d, actor, onDone }: { d: OutreachDraft; actor: string; onDone: () => void }) {
  const me = useMe();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onDone();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const authors = [...new Set([d.created_by, ...d.history.filter((h) => h.action === "edited" || h.action === "created").map((h) => h.by)])];
  const author = !me?.approves_own && authors.some((a) => a.trim().toLowerCase() === actor.trim().toLowerCase());
  const waiting = d.status === "draft";
  return (
    <>
      <FlaggedText text={d.text} flags={d.style_flags} />
      <FlagList flags={d.style_flags} />
      <p className="muted">
        Source: {d.company} · {words(d.theme)} · {d.type}. Proposed tag: {words(d.proposed_interaction_type)} ({d.proposed_because}). Written by {authors.join(", ")}.
      </p>
      <div data-box="decision" className="decision-controls">
        {waiting ? (
          <>
            <label className="field-label">
              Interaction type
              <select value={d.interaction_type} disabled={!actor || busy} onChange={(e) => run(() => api.updateDraft(d.draft_id, { interaction_type: e.target.value as InteractionType }))}>
                {TAGS.map((t) => <option key={t} value={t}>{words(t)}</option>)}
              </select>
            </label>
            <input aria-label="Approval note" placeholder={d.style_flags.length ? "Why the flagged phrases stay (required)" : "Note (optional)"} value={note} onChange={(e) => setNote(e.target.value)} />
            <button
              onClick={() => run(() => api.approveDraft(d.draft_id, { note }))}
              disabled={!actor || author || busy || (d.style_flags.length > 0 && !note.trim())} aria-busy={busy}
              title={!actor ? "Sign in above first" : author ? "Four-eyes: someone who did not write it approves" : d.style_flags.length && !note.trim() ? "Rewrite on the drafting tab, or give a note" : undefined}
            ><Icon name="Approve" />
              Approve for sending
            </button>
            {actor && author && <span className="help-text">A second person is needed: this draft was written by {authors.join(", ")}, and someone who did not write it approves it.</span>}
          </>
        ) : (
          <p>{d.status === "approved" ? `Approved by ${d.approved_by ?? "—"}; mark it as sent in the table.` : `Status: ${d.status}.`}</p>
        )}
        {error && <p className="error-text" role="alert">{error}</p>}
      </div>
    </>
  );
}

function Compose({ actor, onCreated }: { actor: string; onCreated: () => void }) {
  const [records, setRecords] = useState<EngagementRecord[]>([]);
  const [target, setTarget] = useState("");
  const [type, setType] = useState("letter");
  const [text, setText] = useState("");
  const [flags, setFlags] = useState<StyleFlag[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.listEngagementRecords().then(
      (r) => setRecords(r.records as EngagementRecord[]),
      (e) => setError(apiMessage(e)),
    );
  }, []);
  useEffect(() => {
    if (!text.trim()) {
      setFlags([]);
      return;
    }
    const timer = setTimeout(() => api.checkStyle(text).then((r) => setFlags(r.flags), () => undefined), 400);
    return () => clearTimeout(timer);
  }, [text]);
  const options = records.flatMap((r) =>
    r.issues.filter((i) => i.status === "open" || i.status === "stalled").map((i) => ({ value: `${r.company_id}|${i.issue_id}`, label: `${r.name} · ${words(i.theme)}` })),
  );
  async function create() {
    const [company_id, issue_id] = target.split("|");
    setBusy(true);
    setError(null);
    try {
      await api.createDraft({ company_id, issue_id, type, text });
      setText("");
      onCreated();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }
  if (options.length === 0) return <p className="muted">No open engagement yet: open one from a trigger (stage 1) or on the Engagement page.</p>;
  return (
    <>
      <div className="inline-fields">
        <label className="field-label">
          Engagement
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Choose…</option>
            {options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field-label">
          Type
          <select value={type} onChange={(e) => setType(e.target.value)}>
            {TYPES.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="field-label">
        Text (paste a draft from the Engagement page, or write it here)
        <textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {text.trim() && (
        <>
          <h3>Style check, as you type</h3>
          <FlagList flags={flags} />
        </>
      )}
      <div className="toolbar">
        <button onClick={create} disabled={!actor || !target || !text.trim() || busy} aria-busy={busy} title={actor ? undefined : "Sign in above first"}><Icon name="Save" />
          Save draft for approval
        </button>
        <span className="muted">The interaction type is proposed on save; the checkpoint can change it.</span>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </>
  );
}

function BlocklistEditor({ actor, onActivated }: { actor: string; onActivated: () => void }) {
  const { info, error, reload } = usePolicy("phrase_blocklist");
  const [list, setList] = useState<{ note?: string; phrases: BlocklistEntry[] } | null>(null);
  useEffect(() => {
    if (info && list === null) setList(info.active as { phrases: BlocklistEntry[] });
  }, [info, list]);
  if (!info || !list) return <p className={error ? "status-text" : "status-text loading"}>{error ?? "Loading…"}</p>;
  const dirty = JSON.stringify(list) !== JSON.stringify(info.active);
  const setEntry = (i: number, patch: Partial<BlocklistEntry>) =>
    setList({ ...list, phrases: list.phrases.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  return (
    <>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Phrase</th>
              <th>Category</th>
              <th>Suggestion</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {list.phrases.map((p, i) => (
              <tr key={i}>
                <td>
                  <input aria-label="Phrase" value={p.phrase} onChange={(e) => setEntry(i, { phrase: e.target.value })} />
                </td>
                <td>
                  <select aria-label="Category" value={p.category} onChange={(e) => setEntry(i, { category: e.target.value })}>
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {words(c)}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  <input aria-label="Suggestion" value={p.suggestion ?? ""} onChange={(e) => setEntry(i, { suggestion: e.target.value })} />
                </td>
                <td>
                  <button className="link-button" onClick={() => setList({ ...list, phrases: list.phrases.filter((_, j) => j !== i) })}>
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="toolbar">
        <button className="secondary" onClick={() => setList({ ...list, phrases: [...list.phrases, { phrase: "", category: "other", suggestion: "" }] })}><Icon name="Add" />
          Add a phrase
        </button>
      </div>
      <VersionsPanel
        policyId="phrase_blocklist"
        info={info}
        workingCopy={list}
        dirty={dirty}
        actor={actor}
        onSaved={reload}
        onLoad={async (v) => setList((await api.getStewardPolicyVersion("phrase_blocklist", v)) as { phrases: BlocklistEntry[] })}
        onActivated={() => {
          reload();
          onActivated();
        }}
      />
    </>
  );
}

export function DraftingStudio({ onChanged }: { onChanged?: () => void }) {
  const actor = useActor();
  const [drafts, setDrafts] = useState<OutreachDraft[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const pick = useRowPick();
  const load = () => api.listDrafts().then((r) => setDrafts(r.drafts), (e) => setError(apiMessage(e)));
  useEffect(() => {
    load();
  }, []);
  const refresh = () => {
    load();
    onChanged?.();
  };
  async function sent(d: OutreachDraft) {
    setError(null);
    try {
      await api.markDraftSent(d.draft_id);
      refresh();
    } catch (err) {
      setError(apiMessage(err));
    }
  }
  const draft = drafts?.find((d) => d.draft_id === picked) ?? null;
  const selection = useMemo<PanelSelection | null>(
    () => (draft ? {
      title: `${draft.company} · ${words(draft.theme)}`,
      detail: `${draft.type} · ${draft.status === "draft" ? "waiting for approval" : draft.status}`,
      panes: [{ id: "draft", label: "Draft", content: <DraftPane key={`${draft.draft_id}/${draft.status}`} d={draft} actor={actor} onDone={refresh} /> }],
      tabs: {},
      clearOnEscape: () => setPicked(null),
    } : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refresh only reloads the list
    [draft, actor],
  );
  useContextSelection(selection);
  return (
    <>
      <ActorField />
      <Section title="Outreach drafts">
        {error && <p className="error-text" role="alert">{error}</p>}
        {drafts === null ? (
          <p className="status-text loading">Loading…</p>
        ) : drafts.length === 0 ? (
          <p className="muted">No drafts yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Company</th>
                  <th>Type</th>
                  <th>Interaction</th>
                  <th>Style flags</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {[...drafts].reverse().map((d) => (
                  <tr key={d.draft_id} data-row aria-selected={picked === d.draft_id} onClick={() => pick(picked === d.draft_id, () => setPicked(d.draft_id), () => setPicked(null))}>
                    <td>
                      <button type="button" className="row-pick" aria-expanded={picked === d.draft_id}>{d.company} · {words(d.theme)}</button>
                    </td>
                    <td>{d.type}</td>
                    <td>{words(d.interaction_type)}</td>
                    <td>{d.style_flags.length}</td>
                    <td>
                      {d.status === "draft" ? "waiting for approval" : d.status}
                      {d.approved_by ? <span className="muted"> · approved by {d.approved_by}</span> : null}
                    </td>
                    <td>
                      {d.status === "approved" && (
                        <button onClick={(e) => { e.stopPropagation(); void sent(d); }} disabled={!actor} title={actor ? undefined : "Sign in above first"}>
                          Mark as sent
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted">Marking a draft sent logs it on the engagement, with its interaction type.</p>
      </Section>
      <Section title="New outreach draft">
        <Compose actor={actor} onCreated={refresh} />
      </Section>
      <Section title="Phrase blocklist">
        <p className="help-text">
          Phrases flagged in outreach and client-facing text: case-insensitive, whole words. The check flags, a person rewrites; nothing
          is removed automatically.
        </p>
        <BlocklistEditor actor={actor} onActivated={refresh} />
      </Section>
      <Section title="Sent outreach by interaction type">
        <DataTable
          rows={TAGS.map((t) => ({ "interaction type": t, sent: (drafts ?? []).filter((d) => d.status === "sent" && d.interaction_type === t).length }))}
        />
      </Section>
    </>
  );
}
