import "../styles/widgets.css";
import "../styles/portfolios.css";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { SidePanel } from "./workbench/SidePanel";
import { detailOf } from "../lib/board";
import { Icon } from "./Icon";
import { storing, failedLine } from "../lib/storing";

const TARGETS = { programme: "StewardIQ programme", argus: "Argus extraction", transitionPlan: "Transition plan assessment", universe: "A saved universe" };
type Target = keyof typeof TARGETS;
/** Opens a new extraction or transition plan assessment on a saved universe. */
export type SendUniverse = (to: "argus" | "transitionPlan", path: string) => Promise<unknown> | void;
const NEW_PROGRAMME = "";

const programmesQuery = {
  queryKey: ["stewardship-programmes"] as const,
  queryFn: () => typedApi.GET("/api/stewardship/programmes").then((r) => unwrap(r).programmes),
};
const saveUniverse = (company_ids: string[], name: string, names?: Record<string, string>) => storing(() => typedApi.POST("/api/design-studio/universe", { body: { company_ids, name, names } }).then((r) => unwrap(r)));

const left = (count: number, why: string) => (count ? ` ${count} ${why}.` : "");

/** A box of companies to tick, such as `High exposure`. */
export type SendGroup = { label: string; ids: string[] };

/** Sends companies to another area: the ones in `companyIds`, or the ones in the ticked `groups` (Theme Lab, Results), then with the words of saving. */
export function SendPanel({ companyIds, groups, names, name: given, title = "Send companies", start = "programme", notes = [], onSendUniverse, onClose }: {
  companyIds?: string[];
  groups?: SendGroup[];
  /** The names of companies that the portfolio data may not know, by id: a saved universe keeps them. */
  names?: Record<string, string>;
  /** The proposed name of the universe. */
  name: string;
  title?: string;
  /** The target that is chosen when the panel opens. */
  start?: Target;
  /** Lines under the choice, for what to know before sending. */
  notes?: string[];
  onSendUniverse: SendUniverse;
  onClose: () => void;
}) {
  const [target, setTarget] = useState<Target>(start);
  const [unticked, setUnticked] = useState<number[]>([]);
  const ids = groups ? [...new Set(groups.flatMap((g, i) => (unticked.includes(i) ? [] : g.ids)))] : companyIds ?? [];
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
        const sent = await storing(async () => unwrap(await typedApi.POST("/api/design-studio/handoff", { body: { company_ids: ids, ...to } })));
        return `Sent ${sent.added.length} to ${sent.programme_name} as proposed members.${left(sent.already.length, "already there")}${left(sent.skipped.length, "not in the house universe")}`;
      }
      const saved = await saveUniverse(ids, name.trim(), names);
      if (target !== "universe") await onSendUniverse(target, saved.path);
      return `Saved ${saved.company_count} ${saved.company_count === 1 ? "company" : "companies"} as a universe.${left(saved.skipped.length, "without a universe id")}`;
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send.mutate();
  };
  const missing = ids.length === 0 || (newProgramme ? !programmeName.trim() : target !== "programme" && !name.trim());
  const verb = target === "universe" ? "Save" : "Send";
  return (
    <SidePanel title={title} tab="Send" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit} onChange={() => send.reset()}>
        <label className="wg-field">To
          <select value={target} onChange={(e) => setTarget(e.target.value as Target)}>
            {(Object.entries(TARGETS) as [Target, string][]).sort(([a], [b]) => (groups ? Number(b === "universe") - Number(a === "universe") : 0)).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        {groups && (
          <fieldset className="wg-field pf-picks">
            <legend>Which companies</legend>
            {groups.map((g, i) => (
              <label key={g.label} className="pf-pick">
                <input type="checkbox" checked={!unticked.includes(i)} onChange={(e) => setUnticked(e.target.checked ? unticked.filter((x) => x !== i) : [...unticked, i])} />{g.label} <span className="muted">{g.ids.length}</span>
              </label>
            ))}
          </fieldset>
        )}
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
        {notes.map((note) => <p key={note} className="muted">{note}</p>)}
        {groups && target === "universe" && <p className="muted">You find it again in Data Library under Lists, and in every list that offers saved universes, such as Companies in Argus. Ratings and sources stay with this theme.</p>}
        {!groups && <p className="muted">Sends the companies that the filters show now.</p>}
        <button type="submit" className="wg-done" disabled={missing || send.isPending || send.isSuccess} aria-busy={send.isPending}><Icon name={target === "universe" && groups ? "Save" : "Send"} />{groups ? `${verb} ${ids.length} ${ids.length === 1 ? "company" : "companies"}` : "Send"}</button>
        {send.isSuccess && <p role="status">{send.data}</p>}
        {send.isSuccess && groups && target === "universe" && <a className="button-link secondary" href="#/library?kind=lists">Open in Data Library</a>}
        {send.isError && <p className="error-text" role="alert">{failedLine(send.error, (e) => `The companies were not ${target === "universe" ? "saved" : "sent"}. ${detailOf(e)}`)}</p>}
      </form>
    </SidePanel>
  );
}
