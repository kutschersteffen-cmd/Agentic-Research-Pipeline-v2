import { useState } from "react";
import type { S } from "../../../types";
import { DeskForm, Field } from "./DeskForm";
import { actions, useEngagementChange } from "./engagementApi";
import { engagementPath, type OnePage } from "./engagements";
import { Icon } from "../../../components/Icon";

type Investor = S["InvestorIn"];
type Role = Investor["role"];
const ROLES: Record<Role, string> = { lead: "Lead", supports: "Supports" };
const SHARED: [what: string, seen: boolean][] = [["Goal and stage", true], ["Joint letters", true], ["Our holding", false], ["Our notes", false], ["How we plan to vote", false]];

function WhatTheySee() {
  return (
    <table className="co-table dk-table dk-plain">
      <thead><tr><th scope="col">What</th><th scope="col">Other investors see it</th></tr></thead>
      <tbody>{SHARED.map(([what, seen]) => <tr key={what}><td>{what}</td><td>{seen ? "Yes" : "No"}</td></tr>)}</tbody>
    </table>
  );
}

export function WhoTakesPart({ joint }: { joint: NonNullable<OnePage["joint"]> }) {
  const rows: Investor[] = [{ name: "We", role: joint.our_role }, ...joint.investors];
  return (
    <table className="co-table dk-table dk-plain">
      <thead><tr><th scope="col">Investor</th><th scope="col">Role</th></tr></thead>
      <tbody>{rows.map((i, at) => <tr key={at}><td>{i.name}{at === 0 && joint.our_part && <small>{joint.our_part}</small>}</td><td>{ROLES[i.role]}</td></tr>)}</tbody>
    </table>
  );
}

/** Who takes part. Exactly one leads: the one picked last takes the lead from the others. */
export function JointForm({ page, onDone }: { page: OnePage; onDone: () => void }) {
  const [others, setOthers] = useState<Investor[]>(page.joint?.investors ?? [{ name: "", role: "supports" }]);
  const [ourPart, setOurPart] = useState(page.joint?.our_part ?? "");
  const save = useEngagementChange();
  const weLead = others.every((i) => i.role !== "lead");
  const set = (at: number, change: Partial<Investor>) =>
    setOthers(others.map((i, n) => (n === at ? { ...i, ...change } : change.role === "lead" ? { ...i, role: "supports" } : i)));
  return (
    <DeskForm list={engagementPath(page.engagement_id)} title="Join other investors" save="Save" pending={save.isPending} error={save.error} onCancel={onDone}
      onSave={() => save.mutate(() => actions.joint(page.engagement_id, { investors: others, our_role: weLead ? "lead" : "supports", our_part: ourPart }), { onSuccess: onDone })}>
      <div className="dk-row">
        <span>Who takes part</span>
        <div className="dk-investors">
          <p><span>We</span><span>{ROLES[weLead ? "lead" : "supports"]}</span></p>
          {others.map((i, at) => (
            <p key={at}>
              <input required aria-label={`Investor ${at + 1}`} placeholder="Name of the investor" value={i.name} onChange={(e) => set(at, { name: e.target.value })} />
              <select aria-label={`Role of investor ${at + 1}`} value={i.role} onChange={(e) => set(at, { role: e.target.value as Role })}>{Object.entries(ROLES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
              {others.length > 1 && <button type="button" className="link-button" aria-label={`Remove investor ${at + 1}`} onClick={() => setOthers(others.filter((_, n) => n !== at))}>Remove</button>}
            </p>
          ))}
          <button type="button" className="wg-button" onClick={() => setOthers([...others, { name: "", role: "supports" }])}><Icon name="Add" />Add investor</button>
        </div>
      </div>
      <Field label="Our part"><textarea rows={2} placeholder="What we do in it" value={ourPart} onChange={(e) => setOurPart(e.target.value)} /></Field>
      <div className="dk-row"><span>What they see</span><WhatTheySee /></div>
      <div className="dk-row"><span>Check</span><p>Compliance checks who takes part. Nothing is shared before that.</p></div>
    </DeskForm>
  );
}
