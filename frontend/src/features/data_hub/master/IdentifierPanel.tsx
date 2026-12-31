import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { SCHEMES, addIdentifier, correctIdentifier, readAgain, schemeName, type Identifier, type Scheme } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { Failure } from "./Shared";
import { DayField } from "../../../components/DayField";
import { Icon } from "../../../components/Icon";

const localToday = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10); };

/** Adds an identifier, or corrects one: a typing error is replaced, a value that changed ends on its day. */
export function IdentifierPanel({ companyId, identifier, onDone, onClose }: { companyId: string; identifier: Identifier | null; onDone: Done; onClose: () => void }) {
  const [scheme, setScheme] = useState<Scheme>(identifier?.scheme ?? "ISIN");
  const [value, setValue] = useState(identifier?.value ?? "");
  const [kind, setKind] = useState<"typo" | "changed">("typo");
  const [on, setOn] = useState(localToday);
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () => (identifier
      ? correctIdentifier(companyId, identifier.identifier_id, { value, kind, on: kind === "changed" ? on : null })
      : addIdentifier(companyId, { scheme, value })),
    onSuccess: (change) => { onDone(`${change.title}.`, [change]); return readAgain(queryClient); },
  });
  return (
    <SidePanel title={identifier ? `Correct ${schemeName(identifier.scheme)}` : "Add identifier"} tab="Identifier" onClose={onClose}>
      <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        {!identifier && (
          <label className="wg-field">Kind<select value={scheme} onChange={(e) => setScheme(e.target.value as Scheme)}>{SCHEMES.map((s) => <option key={s} value={s}>{schemeName(s)}</option>)}</select></label>
        )}
        <label className="wg-field">Value<input type="text" required value={value} onChange={(e) => setValue(e.target.value)} /></label>
        {identifier && (
          <fieldset className="sm-choices">
            <legend>What happened</legend>
            <label><input type="radio" name="kind" checked={kind === "typo"} onChange={() => setKind("typo")} /><span>Typing error<small>The value is replaced.</small></span></label>
            <label><input type="radio" name="kind" checked={kind === "changed"} onChange={() => setKind("changed")} /><span>Changed on a date<small>The old value stays valid until then.</small></span></label>
          </fieldset>
        )}
        {identifier && kind === "changed" && <label className="wg-field">New value valid from<DayField required max={localToday()} value={on} onChange={setOn} /></label>}
        <Failure error={save.error} />
        <div className="wg-actions sm-actions">
          <button type="submit" className="wg-done" disabled={!value.trim() || value.trim() === identifier?.value || save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save</button>
          <button type="button" className="wg-button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </SidePanel>
  );
}
