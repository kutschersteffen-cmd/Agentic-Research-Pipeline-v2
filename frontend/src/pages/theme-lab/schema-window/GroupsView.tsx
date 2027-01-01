import { useState } from "react";
import { Switch } from "../../../components/ui/Switch";
import type { Change, Draft, DraftGroup, DraftValue } from "./draftApi";
import { OwnValue } from "./OwnValue";

/** What a person changes: a set of keys at once, for all activities or for one. */
export type Send = (change: Change) => void;

const PRESETS = [["recommended", "Recommended"], ["today", "As today"], ["all", "All"], ["none", "None"]] as const;
const countOn = (rows: { on: boolean }[]) => rows.filter((r) => r.on).length;

/** The box of a group: all on, none on, or some (a dash). It reads "3 of 3 on". */
function GroupBox({ name, rows, disabled, onSet }: { name: string; rows: { on: boolean }[]; disabled: boolean; onSet: (on: boolean) => void }) {
  const on = countOn(rows);
  const state = on === rows.length ? "true" : on === 0 ? "false" : "mixed";
  return (
    <button type="button" role="checkbox" aria-checked={state} aria-label={`${name}, all values`} disabled={disabled} className="sw-box" data-state={state} onClick={() => onSet(state !== "true")}>
      <span aria-hidden="true">{state === "true" ? "✓" : state === "mixed" ? "–" : ""}</span>
      <span className="sw-box-text">{on} of {rows.length} on</span>
    </button>
  );
}

function Row({ label, meaning, on, disabled, onChange, marks }: { label: string; meaning: string; on: boolean; disabled: boolean; onChange: (on: boolean) => void; marks?: string[] }) {
  return (
    <li className="sw-row" data-off={!on || undefined}>
      <Switch on={on} label={label} disabled={disabled} onChange={onChange} />
      <div><strong>{label}</strong> {meaning && <span className="muted">{meaning}</span>}</div>
      {marks && marks.length > 0 && <span className="sw-marks">{marks.map((m) => <span key={m} className="sw-mark">{m}</span>)}</span>}
    </li>
  );
}

/** The meaning of a value, from whichever activity has it. */
const meaningOf = (group: DraftGroup, key: string) => group.activities.flatMap((a) => a.values).find((v) => v.key === key)?.meaning ?? "";

/** "For all activities": on its own surface, folded it says how many values each group asks. */
function ForAll({ view, shown, disabled, send }: { view: Draft; shown: (key: string, on: boolean, activity?: string) => boolean; disabled: boolean; send: Send }) {
  const [open, setOpen] = useState(true);
  const rowsOf = (g: DraftGroup) => g.for_all.map((r) => ({ ...r, on: shown(r.key, r.on) }));
  return (
    <section className="sw-forall" aria-label="For all activities" data-open={open}>
      <div className="sw-forall-head">
        <h3>For all activities</h3>
        {open && (
          <div className="seg" role="group" aria-label="Choice of values">
            {PRESETS.map(([id, name]) => <button key={id} type="button" aria-pressed={view.preset === id} disabled={disabled} onClick={() => send({ preset: id })}>{name}</button>)}
          </div>
        )}
        <button type="button" className="secondary sw-fold" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Fold" : "Unfold"}</button>
      </div>
      {!open && <p className="sw-summary">{view.groups.map((g) => `${g.name} ${countOn(rowsOf(g))} of ${g.for_all.length}`).join(", ")}</p>}
      {open && view.groups.map((g) => (
        <div key={g.id} className="sw-group">
          <div className="sw-group-head">
            <div><h4>{g.name}</h4><p className="muted">{g.question}</p></div>
            <GroupBox name={`${g.name} for all activities`} rows={rowsOf(g)} disabled={disabled} onSet={(on) => send({ all: Object.fromEntries(g.for_all.map((r) => [r.key, on])) })} />
          </div>
          <ul className="sw-rows">
            {rowsOf(g).map((r) => (
              <Row key={r.key} label={r.name} meaning={meaningOf(g, r.key)} on={r.on} disabled={disabled} onChange={(on) => send({ all: { [r.key]: on } })}
                marks={r.differs > 0 ? [`${r.differs} ${r.differs === 1 ? "activity differs" : "activities differ"}`] : undefined} />
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function ActivityGroups({ view, activityId, shown, disabled, send }: { view: Draft; activityId: string; shown: (key: string, on: boolean, activity?: string) => boolean; disabled: boolean; send: Send }) {
  return (
    <>
      {view.groups.map((g) => {
        const values: DraftValue[] = g.activities.find((a) => a.activity_id === activityId)?.values ?? [];
        if (values.length === 0) return null;
        const rows = values.map((v) => ({ ...v, on: shown(v.key, v.on, activityId) }));
        return (
          <div key={g.id} className="sw-group">
            <div className="sw-group-head">
              <div><h4>{g.name}</h4><p className="muted">{g.question}</p></div>
              <GroupBox name={`${g.name} of this activity`} rows={rows} disabled={disabled} onSet={(on) => send({ activity: activityId, values: Object.fromEntries(rows.map((r) => [r.key, on])) })} />
            </div>
            <ul className="sw-rows">
              {rows.map((v) => (
                <Row key={v.key} label={v.name} meaning={v.meaning} on={v.on} disabled={disabled} onChange={(on) => send({ activity: activityId, values: { [v.key]: on } })}
                  marks={[...(v.changed_here ? ["Changed here"] : []), ...(v.only_here ? ["Only for this activity"] : [])]} />
              ))}
            </ul>
          </div>
        );
      })}
    </>
  );
}

/** Every activity with its values; one is open at a time. */
export function GroupsView({ view, shown, disabled, send, own, ownPending }: {
  view: Draft; shown: (key: string, on: boolean, activity?: string) => boolean; disabled: boolean; send: Send;
  own: (activityId: string, change: { values: Record<string, boolean> } | { add: { name: string; type: string; asks: string } }) => void; ownPending: boolean;
}) {
  const [opened, setOpened] = useState<string | null>(null);
  const activities = view.groups[0]?.activities ?? [];
  return (
    <>
      <ForAll view={view} shown={shown} disabled={disabled} send={send} />
      <ul className="sw-activities" aria-label="Activities">
        {activities.map((a) => {
          const on = view.groups.reduce((n, g) => n + countOn((g.activities.find((x) => x.activity_id === a.activity_id)?.values ?? []).map((v) => ({ on: shown(v.key, v.on, a.activity_id) }))), 0);
          const total = view.groups.reduce((n, g) => n + (g.activities.find((x) => x.activity_id === a.activity_id)?.values.length ?? 0), 0);
          const isOpen = opened === a.activity_id;
          const differs = view.groups.some((g) => g.activities.find((x) => x.activity_id === a.activity_id)?.values.some((v) => v.changed_here));
          return (
            <li key={a.activity_id} className="sw-activity" data-open={isOpen || undefined}>
              <button type="button" className="sw-activity-head" aria-expanded={isOpen} onClick={() => setOpened(isOpen ? null : a.activity_id)}>
                <strong>{a.name}</strong>
                <span className="muted">ARP asks {on} of {total} values</span>
              </button>
              {isOpen && (
                <div className="sw-activity-body">
                  <ActivityGroups view={view} activityId={a.activity_id} shown={shown} disabled={disabled} send={send} />
                  {(view.own[a.activity_id] ?? []).length > 0 && (
                    <div className="sw-group">
                      <div className="sw-group-head"><div><h4>Your own values</h4><p className="muted">Values you added to this activity.</p></div></div>
                      <ul className="sw-rows">
                        {view.own[a.activity_id].map((o) => <Row key={o.field_id} label={o.name} meaning="" on={o.on} disabled={disabled} onChange={(v) => own(a.activity_id, { values: { [o.field_id]: v } })} marks={["Yours"]} />)}
                      </ul>
                    </div>
                  )}
                  <div className="sw-activity-foot">
                    {!disabled && <OwnValue key={a.activity_id} busy={ownPending} onAdd={(add) => own(a.activity_id, { add })} />}
                    {!disabled && differs && <button type="button" className="secondary" onClick={() => send({ activity: a.activity_id, reset: true })}>Back to the settings for all</button>}
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {view.other.length > 0 && (
        <section className="sw-group" aria-label="Other values">
          <div className="sw-group-head"><div><h4>Other values</h4><p className="muted">Values of the theme that belong to no activity. They are on as long as they are in the schema.</p></div></div>
          <ul className="sw-rows">{view.other.map((o) => <Row key={o.field_id} label={o.name} meaning="" on={o.on} disabled onChange={() => undefined} />)}</ul>
        </section>
      )}
    </>
  );
}
