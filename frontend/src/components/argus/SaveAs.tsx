import { useState, type FormEvent, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { errorDetail } from "../../lib/barrier";
import { savedApi, savedProfilesQuery } from "../../lib/argusSaved";
import type { ArgusFlow as Flow } from "../../types";
import { Icon } from "../Icon";

type What = "study" | "profile";

/** The bar at the end of the Check step: what it says on the left, then Save study, Save profile and Start. A save asks for
 * its name in place of the text, so nothing moves. */
export function StartBar({ flow, busy, children, start, onSaved }: { flow: Flow; busy: boolean; children: ReactNode; start: ReactNode; onSaved: (f: Flow) => void }) {
  const queryClient = useQueryClient();
  const profiles = useQuery(savedProfilesQuery).data ?? [];
  const [what, setWhat] = useState<What | null>(null);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const clean = name.trim();
  const taken = what === "profile" && profiles.some((p) => p.name === clean);
  const ask = (w: What) => {
    setWhat(w);
    setName(w === "study" ? flow.name ?? "" : "");
    setError("");
    setDone("");
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!clean || !what) return;
    setSaving(true);
    try {
      if (what === "study") onSaved(await savedApi.saveStudy(flow.flow_id, clean));
      else {
        await savedApi.saveProfile(flow.flow_id, clean, taken);
        void queryClient.invalidateQueries({ queryKey: savedProfilesQuery.queryKey });
      }
      setDone(what === "study" ? `Study "${clean}" saved. Load it under Companies.` : `Profile "${clean}" saved. Choose it under Extraction Profile.`);
      setWhat(null);
    } catch (err) {
      setError(errorDetail(err as Error));
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="flow-start" role="group" aria-label="Start the run">
      <div role="status" data-behind={what ? "" : undefined}>{done ? <><strong>Saved</strong><span>{done}</span></> : children}</div>
      {what && (
        <form className="flow-save" aria-label={what === "study" ? "Save study" : "Save profile"} onSubmit={save} onKeyDown={(e) => e.key === "Escape" && setWhat(null)}>
          <label>
            {what === "study" ? "Name of the study" : "Name of the profile"}
            <input autoFocus required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <button type="submit" disabled={saving || !clean} aria-busy={saving}>{taken ? "Replace" : "Save"}</button>
          <button type="button" className="secondary" onClick={() => setWhat(null)}>Cancel</button>
          <span role={error ? "alert" : undefined} className={error ? "error-text" : "muted"}>
            {error || (taken ? "A profile has this name." : what === "study" ? "Companies, documents, schema, settings and rules" : "Schema, settings and rules")}
          </span>
        </form>
      )}
      <div className="flow-start-buttons">
        <button type="button" className="secondary" disabled={busy || saving || !flow.companies.length} aria-expanded={what === "study"} onClick={() => ask("study")}><Icon name="Save" />Save study</button>
        <button type="button" className="secondary" disabled={busy || saving || !flow.schema_choice} aria-expanded={what === "profile"} onClick={() => ask("profile")}><Icon name="Save" />Save profile</button>
        {start}
      </div>
    </div>
  );
}
