import { useState } from "react";
import type { S } from "../../../../types";
import { DeskForm, Field } from "../DeskForm";
import { send } from "./api";
import type { Change } from "./ReportSection";
import { reportPath, type Report } from "./reports";
import { DayField } from "../../../../components/DayField";

const ROLES: S["Signature"]["role"][] = ["Chair", "Chief Executive", "Chief Investment Officer"];

/** Who approved the report under the UK Stewardship Code and who signed it: entered once, after the approval in ARP. */
export function SignForm({ report, change, onDone }: { report: Report; change: Change; onDone: () => void }) {
  const [signature, setSignature] = useState<S["Signature"]>({ body: "", approved_on: "", name: "", role: "Chair" });
  const set = (more: Partial<S["Signature"]>) => setSignature({ ...signature, ...more });
  return (
    <DeskForm list={reportPath(report.id)} title="Record the signature" save="Save the signature" pending={change.isPending} error={null} onSave={() => change.mutate(() => send.signature(report, signature), { onSuccess: onDone })} onCancel={onDone}>
      <Field label="Approved by"><input required maxLength={200} placeholder="Governing body" value={signature.body} onChange={(e) => set({ body: e.target.value })} /></Field>
      <Field label="On"><DayField required value={signature.approved_on} onChange={(approved_on) => set({ approved_on })} /></Field>
      <Field label="Signed by"><input required maxLength={200} placeholder="Name" value={signature.name} onChange={(e) => set({ name: e.target.value })} /></Field>
      <Field label="Role"><select value={signature.role} onChange={(e) => set({ role: e.target.value as S["Signature"]["role"] })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></Field>
    </DeskForm>
  );
}
