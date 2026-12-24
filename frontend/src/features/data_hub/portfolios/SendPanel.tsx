import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { Icon } from "../../../components/Icon";

const TARGETS = { programme: "StewardIQ programme", argus: "Argus extraction", transitionPlan: "Transition plan assessment", universe: "A saved universe" };
type Target = keyof typeof TARGETS;
/** Opens a new extraction or transition plan assessment on a saved universe. */
export type SendUniverse = (to: "argus" | "transitionPlan", path: string) => Promise<unknown> | void;
const NEW_PROGRAMME = "";

const programmesQuery = {
  queryKey: ["stewardship-programmes"] as const,
  queryFn: () => typedApi.GET("/api/stewardship/programmes").then((r) => unwrap(r).programmes),
};
const saveUniverse = (company_ids: string[], name: string) => typedApi.POST("/api/design-studio/universe", { body: { company_ids, name } }).then((r) => unwrap(r));

const left = (count: number, why: string) => (count ? ` ${count} ${why}.` : "");

/** Sends the companies of the holdings table to another area. */
export function SendPanel({ companyIds, name: given, onSendUniverse, onClose }: {
  companyIds: string[];
  /** The proposed name of the universe. */
  name: string;
  onSendUniverse: SendUniverse;
  onClose: () => void;
}) {
  const [target, setTarget] = useState<Target>("programme");
  const [chosen, setChosen] = useState<string | null>(null);
  const [programmeName, setProgrammeName] = useState("");
  const [name, setName] = useState(given);
  const programmes = useQuery({ ...programmesQuery, enabled: target === "programme" });
  const programme = chosen ?? programmes.data?.[0]?.programme_id ?? NEW_PROGRAMME;
  const newProgramme = target === "programme" && programme === NEW_PROGRAMME;

  const send = useMutation({
    mutationFn: async (): Promise<string> => {
      if (target === "programme") {
        const to = newProgramme ? { programme_name: programmeName.trim() } : { programme_id: programme };
        const sent = unwrap(await typedApi.POST("/api/design-studio/handoff", { body: { company_ids: companyIds, ...to } }));
        return `Sent ${sent.added.length} to ${sent.programme_name} as proposed members.${left(sent.already.length, "already there")}${left(sent.skipped.length, "not in the house universe")}`;
      }
      const saved = await saveUniverse(companyIds, name.trim());
      if (target !== "universe") await onSendUniverse(target, saved.path);
      return `Saved ${saved.company_count} ${saved.company_count === 1 ? "company" : "companies"} as a universe.${left(saved.skipped.length, "without a universe id")}`;
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send.mutate();
  };
  const missing = newProgramme ? !programmeName.trim() : target !== "programme" && !name.trim();
  return (
    <SidePanel title="Send companies" tab="Send" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit} onChange={() => send.reset()}>
        <label className="wg-field">To
          <select value={target} onChange={(e) => setTarget(e.target.value as Target)}>
            {Object.entries(TARGETS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        {target === "programme" && (
          <label className="wg-field">Programme
            <select value={programme} onChange={(e) => setChosen(e.target.value)}>
              {programmes.data?.map((p) => <option key={p.programme_id} value={p.programme_id}>{p.name}</option>)}
              <option value={NEW_PROGRAMME}>New programme</option>
            </select>
          </label>
        )}
        {newProgramme && <label className="wg-field">Name of the programme<input type="text" value={programmeName} onChange={(e) => setProgrammeName(e.target.value)} /></label>}
        {target !== "programme" && <label className="wg-field">Name of the universe<input type="text" value={name} onChange={(e) => setName(e.target.value)} /></label>}
        {programmes.isError && <p className="error-text" role="alert">{`The programmes could not be loaded. ${detailOf(programmes.error)}`}</p>}
        <p className="muted">Sends the companies that the filters show now.</p>
        <button type="submit" className="wg-done" disabled={missing || send.isPending || send.isSuccess} aria-busy={send.isPending}><Icon name="Send" />Send</button>
        {send.isSuccess && <p role="status">{send.data}</p>}
        {send.isError && <p className="error-text" role="alert">{`The companies were not sent. ${detailOf(send.error)}`}</p>}
      </form>
    </SidePanel>
  );
}
