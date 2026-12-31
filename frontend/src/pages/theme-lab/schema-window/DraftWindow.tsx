import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { HoldButton } from "../../../components/ui/HoldButton";
import { Modal, Question } from "../../../components/ui/Modal";
import { schemaHref } from "../../../lib/schemaAddress";
import type { DataPointSchema, FieldDefinition } from "../../../types";
import { WindowPlace } from "../../../features/transition/workbench/place";
import { saveDraft } from "../../../features/transition/workbench/queries";
import { SchemaView } from "../../../features/transition/workbench/SchemaView";
import { useWindowPlace } from "../../../features/transition/workbench/useWindowPlace";
import "../../../features/transition/workbench/workbench.css";
import { companiesHref } from "../../theme-builder/address";
import { Loading } from "../../theme-builder/parts";
import { refOf, type ThemeState } from "../../theme-builder/themeApi";
import { useMe } from "../../../lib/reviewer";
import { draftKey, isStale, useApprove, useChange, useDiscard, useDraft, useSchemas, type Change, type Draft, type Field } from "./draftApi";
import { FieldsView } from "./FieldsView";
import { count, ruleCount, typeName } from "./names";
import { GroupsView } from "./GroupsView";
import { StandardRules } from "./StandardRules";
import type { NewValue } from "./OwnValue";
import { ruleAreas } from "./ruleAreas";
import { errorDetail } from "../../../lib/themeLayers";
import "./window.css";

type View = "groups" | "fields" | "rules";
type Status = { kind: "saved"; text: string } | { kind: "error"; text: string; retry: () => void } | { kind: "stale" } | null;
type Done = { version: number; by: string | null; at: string | null; activities: number; values: number };

const when = (at: string | null) => (at ? new Date(at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "");
const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "value";

/** What the screen shows at once of a change, until the server has answered: the keys of the change that set one value. */
function marksOf(change: Change): Record<string, boolean> {
  if (change.all) return Object.fromEntries(Object.entries(change.all).map(([k, v]) => [`*:${k}`, v]));
  if (change.activity && change.values) return Object.fromEntries(Object.entries(change.values).map(([k, v]) => [`${change.activity}:${k}`, v]));
  return {};
}

/** The window "Draft Schema" / "Schema, version N": which values ARP asks for, for all activities and for each one; changed at once, approved by an approver. */
export function DraftWindow({ theme, onClose, onApproved, onProfile }: { theme: ThemeState; onClose: () => void; onApproved: (said: string) => void; onProfile?: () => void }) {
  const ref = refOf(theme);
  const qc = useQueryClient();
  const me = useMe();
  const draft = useDraft(ref);
  const change = useChange(ref);
  const discard = useDiscard(ref);
  const approve = useApprove(ref);
  const { part, place, leave } = useWindowPlace();
  const [groups, setGroups] = useState(true);
  const view: View = groups ? "groups" : part === "rules" ? "rules" : "fields";
  const setView = (next: View) => {
    if (next === "groups") return leave(() => setGroups(true));
    setGroups(false);
    place.go(next === "rules" ? "rules" : "");
  };
  const [picking, setPicking] = useState(false);
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const [status, setStatus] = useState<Status>(null);
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState<Done | null>(null);
  const [busy, setBusy] = useState(false);
  const last = useRef<(() => void) | null>(null);
  const schemas = useSchemas(picking);
  const data = draft.data;
  const canEdit = me !== null && me.role !== "viewer";

  const fail = (e: unknown) => setStatus(isStale(e) ? { kind: "stale" } : { kind: "error", text: errorDetail(e), retry: () => last.current?.() });
  const send = (c: Change) => {
    last.current = () => send(c);
    setStatus(null);
    const marks = marksOf(c);
    setPending((p) => ({ ...p, ...marks }));
    // mutateAsync: the callbacks of `mutate` run for the latest call only, so an earlier switch would stay where it was put.
    change.mutateAsync(c).then(() => setStatus({ kind: "saved", text: "Draft saved." }), fail)
      .finally(() => setPending((p) => Object.fromEntries(Object.entries(p).filter(([k]) => !(k in marks)))));
  };
  const shown = (key: string, on: boolean, activity?: string) => pending[`${activity ?? "*"}:${key}`] ?? on;

  /** Stores fields through the draft endpoint of the Workbench: own values and rules. */
  const store = async (fields: FieldDefinition[]) => {
    if (!data) return false;
    setBusy(true);
    setStatus(null);
    last.current = () => void store(fields);
    try {
      await saveDraft(data.schema as unknown as DataPointSchema, { ...(data.schema as unknown as DataPointSchema), fields });
      await qc.invalidateQueries({ queryKey: ["theme-builder"] });
      setStatus({ kind: "saved", text: "Draft saved." });
      return true;
    } catch (e) {
      fail(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const own = (activityId: string, c: { values: Record<string, boolean> } | { add: NewValue }) => {
    if ("values" in c) return send({ activity: activityId, values: c.values });
    if (!data) return;
    const base = `${theme.taxonomy_id}_${activityId}_own_${slug(c.add.name)}`;
    const taken = new Set((data.schema.fields ?? []).map((f) => f.field_id));
    let id = base;
    for (let n = 2; taken.has(id); n += 1) id = `${base}_${n}`;
    const field = { field_id: id, name: c.add.name, data_type: c.add.type, description: c.add.asks, extraction_instructions: c.add.asks, seed_keywords: [], required: false } as unknown as Field;
    void store([...((data.schema.fields ?? []) as unknown as FieldDefinition[]), field as unknown as FieldDefinition]);
  };

  const approveNow = () => {
    setStatus(null);
    approve.mutateAsync().then(() => {
      const fresh = qc.getQueryData<Draft>(draftKey(ref));
      const v = fresh?.approved;
      const result: Done = { version: v?.version ?? fresh?.schema.version ?? 1, by: v?.released_by && v.released_by === me?.user_id ? me.name : (v?.released_by ?? null), at: v?.released_at ?? null, activities: fresh?.groups[0]?.activities.length ?? 0, values: fresh?.schema.fields?.length ?? 0 };
      setDone(result);
      onApproved(`Schema version ${result.version} is approved`);
    }, fail);
  };
  const discardNow = () => {
    setAsking(false);
    discard.mutate(undefined, { onSuccess: () => setStatus({ kind: "saved", text: "Draft discarded." }), onError: fail });
  };

  const head = data?.schema.release_flag ? `Schema, version ${data.schema.version}` : "Draft Schema";
  const workbench = data && <a className="button-link secondary" href={schemaHref(data.schema.schema_id!)}>Open in Schema Workbench</a>;
  const released = data?.schema.release_flag === true;
  const wayOn = onProfile && released; // also for a viewer, who changes nothing
  const activities = data?.groups[0]?.activities.length ?? 0;
  const values = data?.schema.fields?.length ?? 0;
  const fromSchema = data?.source === "schema";

  return (
    <Modal title={head} wide onAskClose={() => leave(onClose)} onClose={onClose} tools={workbench} foot={!data || done || (!wayOn && (!canEdit || (released && !status))) ? undefined : <Foot
      next={wayOn ? { onProfile, companies: companiesHref(ref) } : undefined} status={status} released={released} approver={me?.role === "approver"} busy={approve.isPending} back={data.approved && !released ? data.approved.version : null}
      onApprove={approveNow} onBack={() => setAsking(true)} onAgain={() => { setStatus(null); void qc.invalidateQueries({ queryKey: draftKey(ref) }); }} />}>
      {draft.isPending && <Loading />}
      {draft.error && <p className="tb-failure" role="alert">{errorDetail(draft.error)}</p>}
      {data && done && (
        <div className="sw-done" role="status">
          <svg viewBox="0 0 48 48" aria-hidden="true" className="sw-check"><circle cx="24" cy="24" r="22" /><path d="M14 25l7 7 13-15" /></svg>
          <h3>Schema version {done.version} is approved</h3>
          <p>{done.by ? `By ${done.by}` : "Approved"}{done.at ? `, ${when(done.at)}` : ""}.</p>
          <p className="muted">{count(done.activities, "activity", "activities")}, {count(done.values, "value", "values")}.</p>
          <div className="sw-done-actions">
            <button type="button" className="secondary" onClick={onClose}>Close</button>
            {onProfile && <button type="button" onClick={onProfile}>Next: Extraction Profile</button>}
            <a className={onProfile ? "button-link secondary" : "button-link"} href={companiesHref(ref)}>Next: Companies</a>
          </div>
        </div>
      )}
      {data && !done && (
        <WindowPlace.Provider value={place}><div className="sw">
          <p className="sw-line"><strong>{theme.name}</strong> <span className="muted">{count(activities, "activity", "activities")}, {count(values, "value", "values")}</span></p>
          <p className="muted sw-line">Runs do not read these values yet.</p>
          <div className="sw-controls">
            <div className="sw-control"><span className="swb-label">Values come from</span>
              <div className="seg" role="group" aria-label="Values come from">
                <button type="button" aria-pressed={!picking && !fromSchema} onClick={() => { setPicking(false); if (fromSchema) send({ source: "graph" }); }}>Theme Graph</button>
                <button type="button" aria-pressed={picking || fromSchema} disabled={!canEdit} onClick={() => setPicking(true)}>A schema you have</button>
              </div>
            </div>
            <div className="sw-control"><span className="swb-label">View</span>
              <div className="seg" role="group" aria-label="View">
                {([["groups", "Groups"], ["fields", "Fields"], ["rules", "Rules"]] as const).map(([id, name]) => (
                  <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{name}{id === "rules" && <span className="sw-count"> {ruleCount(data)}</span>}</button>
                ))}
              </div>
            </div>
          </div>
          {picking && !fromSchema && (
            <div className="sw-pick" role="group" aria-label="Schemas you have">
              {schemas.isPending && <Loading />}
              {schemas.data?.filter((s) => s.schema_id !== data.schema.schema_id).map((s) => (
                <button key={`${s.schema_id}-${s.version}`} type="button" className="sw-pick-row" onClick={() => { send({ source: "schema", schema_id: s.schema_id, version: s.version }); setPicking(false); }}>
                  <strong>{s.name}</strong><span className="muted">{s.field_count} values</span>
                </button>
              ))}
              {schemas.data?.length === 0 && <p className="muted">No other released schema.</p>}
            </div>
          )}
          {fromSchema && data.groups[0] ? (
            <section className="sw-group" aria-label={data.groups[0].name}>
              <div className="sw-group-head"><div><h4>{data.groups[0].name}</h4><p className="muted">These are copies of the values of that schema. Switch back to Theme Graph to choose values again.</p></div></div>
              <ul className="sw-rows">{(data.groups[0].values ?? []).map((v) => <li key={String(v.field_id)} className="sw-row"><div><strong>{String(v.name)}</strong> <span className="muted">{typeName(String(v.type))}</span></div></li>)}</ul>
            </section>
          ) : (
            <>
              {view === "groups" && <GroupsView view={data} shown={shown} disabled={!canEdit} send={send} own={own} ownPending={busy} />}
              {view === "fields" && <FieldsView key={place.arrival.fieldId} view={data} opened={place.arrival} shown={shown} disabled={!canEdit} send={send} own={own} />}
            </>
          )}
          {view === "rules" && <StandardRules theme={ref} draft={data} disabled={!canEdit} onSaid={(text) => setStatus({ kind: "saved", text })} />}
          {view === "rules" && (
            <div className="swb swb-modal"><div className="swb-below"><div className="swb-chosen">
              <SchemaView schemaId={data.schema.schema_id!} part="rules" row={undefined} areas={ruleAreas(data, theme.taxonomy_id)} />
            </div></div></div>
          )}
        </div></WindowPlace.Provider>
      )}
      {asking && (
        <Question title="Discard this draft?" onNo={() => setAsking(false)} foot={<>
          <button type="button" className="secondary" onClick={() => setAsking(false)}>Keep it</button>
          <button type="button" onClick={discardNow}>Discard</button>
        </>}>
          <p>Runs use version {data?.approved?.version} until you approve a draft. This draft and its choice of values are deleted.</p>
        </Question>
      )}
    </Modal>
  );
}

/** The foot: what was saved or went wrong, and for an approver the hold to approve. */
function Foot({ next, status, released, approver, busy, back, onApprove, onBack, onAgain }: {
  next?: { onProfile: () => void; companies: string }; status: Status; released: boolean; approver: boolean; busy: boolean; back: number | null; onApprove: () => void; onBack: () => void; onAgain: () => void;
}) {
  return (
    <>
      {(!released || status) && <p className="sw-status" role="status" data-tone={status?.kind === "saved" ? undefined : status ? "bad" : undefined}>
        {status?.kind === "saved" && status.text}
        {status?.kind === "error" && <>{status.text} <button type="button" className="link-button" onClick={status.retry}>Try again</button></>}
        {status?.kind === "stale" && <>Someone changed this schema. Load it again. <button type="button" className="link-button" onClick={onAgain}>Load again</button></>}
      </p>}
      {!released && !approver && <span className="sw-waits">An approver has to approve this schema.</span>}
      {back !== null && <button type="button" className="secondary" onClick={onBack}>Back to version {back}</button>}
      {next && <button type="button" onClick={next.onProfile}>Next: Extraction Profile</button>}
      {next && <a className="button-link secondary" href={next.companies}>Next: Companies</a>}
      {!released && approver && <HoldButton disabled={busy} aria-busy={busy} onHold={onApprove}>Approve schema</HoldButton>}
    </>
  );
}
