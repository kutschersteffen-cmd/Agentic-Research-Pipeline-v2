import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { keepApart, mergeInto, mergePreviewQuery, readAgain, schemeName, type Change, type TwinEntry, type TwinGroup } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { Failure, NotRead, count, euros } from "./Shared";
import { Icon } from "../../../components/Icon";
import { afterwards } from "../../../lib/storing";

const about = (e: TwinEntry): [string, string][] => [
  ...e.identifiers.map((i): [string, string] => [schemeName(i.scheme), i.value]),
  ["Country", e.country ?? "Not known"],
  ["Sector", e.sector ?? "Not known"],
  ...e.held_in.map((h): [string, string] => [h.portfolio, euros(h.value_eur)]),
  ["Votes", count(e.votes)],
  ["Engagements", count(e.engagements)],
];

/** The entries of one name side by side, then either way after a second click: the merge with what it moves, or the names that tell them apart. */
export function TwinsPanel({ group, onDone, onClose }: { group: TwinGroup; onDone: Done; onClose: () => void }) {
  const [main, setMain] = useState(group.entries[0].company_id);
  const [step, setStep] = useState<"compare" | "merge" | "apart">("compare");
  const [names, setNames] = useState(() => Object.fromEntries(group.entries.map((e) => [e.company_id, e.name_apart])));
  const drops = group.entries.map((e) => e.company_id).filter((id) => id !== main);
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: async (how: "merge" | "apart") => {
      const changes: Change[] = [];
      if (how === "apart") changes.push(await keepApart(names));
      else await mergeInto(main, drops, (change) => changes.push(change));
      return changes;
    },
    onSuccess: (changes, how) => onDone(how === "merge" ? `${group.name} is one company now.` : `${group.name} stays apart, under different names.`, changes),
    onSettled: (_, error) => afterwards(error, readAgain(queryClient)),
  });
  const preview = useQuery({ ...mergePreviewQuery(main, drops), enabled: step === "merge" && save.isIdle }); // not again once they are merged
  const back = <button type="button" className="wg-button" onClick={() => { save.reset(); setStep("compare"); }}><Icon name="Back" />Back</button>;
  const first = (advice: TwinGroup["advice"]) => (group.advice === advice ? "wg-done" : "wg-button");
  return (
    <SidePanel title={group.name} tab="Compare" onClose={onClose}>
      <div className="wg-edit">
        {step === "compare" && (
          <>
            {group.entries.map((e, i) => (
              <section key={e.company_id}>
                <h3>{`Entry ${i + 1}`}</h3>
                <dl className="pf-facts sm-figures">{about(e).map(([what, value], n) => <div key={n}><dt>{what}</dt><dd>{value}</dd></div>)}</dl>
              </section>
            ))}
            <p className="muted">{group.advice === "Merge" ? "Nothing known tells them apart, so ARP suggests merging them." : "Their country or sector differs, so ARP suggests keeping them apart."}</p>
            <div className="wg-actions sm-actions">
              <button type="button" className={first("Merge")} onClick={() => setStep("merge")}>Merge</button>
              <button type="button" className={first("Keep apart")} onClick={() => setStep("apart")}>Keep apart</button>
            </div>
          </>
        )}
        {step === "merge" && (
          <>
            <fieldset className="sm-choices">
              <legend>Main entry, its name and country stay</legend>
              {group.entries.map((e, i) => (
                <label key={e.company_id}>
                  <input type="radio" name="main" checked={e.company_id === main} onChange={() => setMain(e.company_id)} />
                  <span>{`Entry ${i + 1}`}<small>{[e.name, e.country, e.identifiers[0]?.value].filter(Boolean).join(", ")}</small></span>
                </label>
              ))}
            </fieldset>
            {!preview.data ? <NotRead query={preview} what="what the merge moves" /> : (
              <section>
                <h3>Moves to the main entry</h3>
                {preview.data.length === 0 ? <p className="muted">Only the identifiers.</p> : <dl className="pf-facts sm-figures">{preview.data.map(([what, rows]) => <div key={what}><dt>{what}</dt><dd>{count(rows)}</dd></div>)}</dl>}
              </section>
            )}
            <div className="wg-actions sm-actions">
              <button type="button" className="wg-done" disabled={!preview.data || save.isPending} aria-busy={save.isPending} onClick={() => save.mutate("merge")}>Merge</button>
              {back}
            </div>
          </>
        )}
        {step === "apart" && (
          <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); save.mutate("apart"); }}>
            {group.entries.map((e, i) => (
              <label key={e.company_id} className="wg-field">{`Name of entry ${i + 1}`}<input type="text" required value={names[e.company_id]} onChange={(ev) => setNames({ ...names, [e.company_id]: ev.target.value })} /></label>
            ))}
            <p className="muted">ARP does not ask about these companies again.</p>
            <div className="wg-actions sm-actions">
              <button type="submit" className="wg-done" disabled={save.isPending} aria-busy={save.isPending}>Keep apart</button>
              {back}
            </div>
          </form>
        )}
        <Failure error={save.error} />
      </div>
    </SidePanel>
  );
}
