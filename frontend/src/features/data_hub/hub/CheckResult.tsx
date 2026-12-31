import { useState, type ReactNode } from "react";
import { parseIntakeError } from "../../../lib/holdings";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { isConflict } from "../../../lib/runReview";
import { when } from "../../../lib/runs";
import { Section } from "../release/parts";
import { refusalOf } from "../release/api";
import type { Check, FileFeed, LoadOptions, Upload } from "./api";
import { fieldName, FIELDS, stillNeeded } from "./columns";
import { counted } from "./hubText";
import { Parts } from "./LoadParts";

type Props = {
  feed: FileFeed; check: Check; loading: boolean;
  /** Why the file was not loaded, after `Load`. */
  failure: Error | null;
  onLoad: (options: Omit<LoadOptions, "remember">) => void;
};

/** What ARP found in the file: rows to correct, or what the load would change, with the button `Load`. */
export function CheckResult({ feed, check, loading, failure, onLoad }: Props) {
  const [keepHeld, setKeepHeld] = useState(true);
  const mayRelease = useMe()?.role === "approver";
  const refused = failure ? parseIntakeError(failure).errors as Check["errors"] : [];
  const errors = check.errors.length > 0 ? check.errors : refused;
  if (errors.length > 0) return <Errors feed={feed} errors={errors} />;

  const taken = check.parts.filter((p) => p.same_slot);
  const replace = taken.length > 0 || (!!failure && isConflict(failure.message));
  const leftOut = check.columns.filter((c) => !c.field).map((c) => c.header);
  return (
    <Section title="Check">
      {check.master ? <Master master={check.master} keepHeld={keepHeld} onKeepHeld={setKeepHeld} /> : <Parts feed={feed} parts={check.parts} />}
      {check.jumps.length > 0 && <p>{check.jumps.length} {check.jumps.length === 1 ? "value" : "values"} changed at least five times over. After the load each one is an open point to keep or to leave out.</p>}
      {leftOut.length > 0 && <p className="muted">Columns not used: {leftOut.join(", ")}.</p>}
      {taken.map((p) => <p key={p.source_id}>{p.name} was loaded already, {when(p.same_slot!.at)}{p.same_slot!.by && ` by ${p.same_slot!.by}`}, with {counted(p.same_slot!.rows, "row")}. This file replaces it.</p>)}
      {feed === "security_master" && !mayRelease
        ? <p>Only an approver can load the Security Master file.</p>
        : <span className="wg-actions"><button type="button" className="btn-primary" disabled={loading} aria-busy={loading} onClick={() => onLoad({ replace, keepHeld })}>{replace ? "Replace" : "Load"}</button><a className="button-link secondary" href="#/feeds">Cancel</a></span>}
      {failure && <p className="error-text" role="alert">{refusalOf(failure)}</p>}
      <p className="muted">The file goes into the new state. Everyone sees the data in use until that state is released.</p>
    </Section>
  );
}

type Chosen = NonNullable<Upload["columns"]>;

/** The question what each header of the file holds; `children`: what follows the answer. */
export function Columns({ feed, columns, chosen, onChoose, children }: {
  feed: FileFeed; columns: Check["columns"]; chosen: Chosen; onChoose: (chosen: Chosen) => void; children: ReactNode;
}) {
  const missing = stillNeeded(feed, chosen);
  const used = (id: string, header: string) => Object.entries(chosen).some(([h, field]) => field === id && h !== header);
  return (
    <Section title="Columns">
      <p>ARP does not know every column of this file. Say what they hold, then check the file again.</p>
      <div className="scroll-box dh-points-box" role="region" aria-label="Columns" tabIndex={0}>
        <table className="co-table dh-table dh-columns">
          <caption className="visually-hidden">Columns</caption>
          <thead><tr><th scope="col">In the file</th><th scope="col">Example</th><th scope="col">Means</th></tr></thead>
          <tbody>
            {columns.map((c) => (
              <tr key={c.header} data-still="">
                <td>{c.header}</td><td data-head="Example">{c.example || "–"}</td>
                <td data-head="Means">
                  <select aria-label={`${c.header} means`} value={chosen[c.header] ?? ""} onChange={(e) => onChoose({ ...chosen, [c.header]: e.target.value || null })}>
                    <option value="">Leave out</option>
                    {FIELDS[feed].map(([id, name]) => <option key={id} value={id} disabled={used(id, c.header)}>{name}</option>)}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {missing.length > 0 && <p className="dh-status" data-tone="person" role="status">Still needed: {missing.join(", ")}</p>}
      {children}
    </Section>
  );
}

function Errors({ feed, errors }: { feed: FileFeed; errors: Check["errors"] }) {
  const { shown, search } = useListSearch(errors, (e) => `${e.row ?? ""} ${e.value ?? ""} ${e.message}`, "Search rows");
  const rows = new Set(errors.map((e) => e.row).filter((r) => r !== null)).size;
  return (
    <Section title={rows ? `${rows} ${rows === 1 ? "row has" : "rows have"} errors` : "The file has errors"}>
      <div role="alert"><p>Nothing was changed.</p><p>Correct the file and choose it again.</p></div>
      {search}
      <div className="scroll-box dh-points-box" role="region" aria-label="Errors in the file" tabIndex={0}>
        <table className="co-table dh-table">
          <caption className="visually-hidden">Errors in the file</caption>
          <thead><tr><th scope="col">Row</th><th scope="col">Column</th><th scope="col">Value</th><th scope="col">What is wrong</th><th scope="col">How to fix it</th></tr></thead>
          <tbody>
            {shown.map((e, i) => (
              <tr key={i} data-still="">
                <td>{e.row ?? "File"}</td><td data-head="Column">{e.column ? fieldName(feed, e.column) : "–"}</td><td data-head="Value">{e.value ?? "–"}</td>
                <td data-head="What is wrong">{e.message}</td><td data-head="How to fix it">{e.fix ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

const CHANGE = { new: "New", changed: "Changed", gone: "Gone" };

function Master({ master, keepHeld, onKeepHeld }: { master: NonNullable<Check["master"]>; keepHeld: boolean; onKeepHeld: (keep: boolean) => void }) {
  const { shown, search } = useListSearch(master.rows, (r) => `${r.name} ${CHANGE[r.kind]}`, "Search companies");
  return (
    <>
      <p>{counted(master.companies, "company", "companies")}: {master.new.toLocaleString("en")} new, {master.changed.toLocaleString("en")} changed, {master.gone.toLocaleString("en")} gone.</p>
      {master.gone_held > 0 && (
        <label className="dh-check"><input type="checkbox" checked={keepHeld} onChange={(e) => onKeepHeld(e.target.checked)} />Keep the {master.gone_held} {master.gone_held === 1 ? "company that is" : "companies that are"} gone from the file but still held</label>
      )}
      {master.conflicts.length > 0 && <><p>The identifiers of these companies belong to more than one company in ARP:</p><ul className="scroll-box dh-conflicts">{master.conflicts.map((c) => <li key={c}>{c}</li>)}</ul></>}
      {master.rows.length > 0 && (
        <>
          {search}
          <div className="scroll-box dh-points-box" role="region" aria-label="Companies that change" tabIndex={0}>
            <table className="co-table dh-table">
              <caption className="visually-hidden">Companies that change</caption>
              <thead><tr><th scope="col">Company</th><th scope="col">What</th><th scope="col">Held in</th></tr></thead>
              <tbody>{shown.map((r) => <tr key={`${r.issuer_id} ${r.kind}`} data-still=""><td>{r.name || r.issuer_id}</td><td data-head="What">{CHANGE[r.kind]}</td><td data-head="Held in">{r.held_in.join(", ") || "–"}</td></tr>)}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
