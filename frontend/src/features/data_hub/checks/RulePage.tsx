import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useListSearch } from "../../../lib/useListSearch";
import { readAgain } from "../master/queries";
import { HubPage, NotRead } from "../release/parts";
import { useHubAccess } from "../release/access";
import { ruleQuery, type ChecksState, type CompanyHit, type Hit, type LinkHit, type Rule, type ValueHit } from "./api";
import { HitPanel, type Done } from "./HitPanel";
import { NOT_HELD, isCompanyRule, isValueRule, knownFrom, num, valueText } from "./text";
import { Undo, type Message } from "./Undo";

const ABOVE = [{ label: "Data Checks", href: "#/checks" }];
const MOST = 5000;
type Part = "open" | "accepted";

/** `#/checks/<rule id>`: what breaks one rule, with a panel to fix a row or to accept it. */
export function RulePage({ ruleId, state }: { ruleId: string; state: ChecksState }) {
  const known = state.rules.find((r) => r.id === ruleId);
  const view = useQuery({ ...ruleQuery(ruleId), enabled: !!known });
  if (!known) return <HubPage title="Data Checks" above={[]}><p role="alert">There is no rule of this name.</p></HubPage>;
  if (!view.data) return <HubPage title={known.title} above={ABOVE}><NotRead read={view} failed="ARP could not read the list. The data has not changed." /></HubPage>;
  return <Found rule={view.data.rule} total={view.data.total} open={view.data.hits} accepted={view.data.accepted} />;
}

const keyOf = (hit: Hit) => hit.key;

function Found({ rule, total, open, accepted }: { rule: Rule; total: number; open: Hit[]; accepted: Hit[] }) {
  const { mayPrepare } = useHubAccess();
  const cache = useQueryClient();
  const company = isCompanyRule(rule);
  const [part, setPart] = useState<Part>("open");
  const [held, setHeld] = useState("all");
  const [pick, setPick] = useState<string | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const inPart = part === "accepted" ? accepted : open;
  const ofHeld = company && held !== "all" ? (inPart as CompanyHit[]).filter((h) => (held === NOT_HELD ? h.held_in.length === 0 : h.held_in.includes(held))) : inPart;
  const { shown, search } = useListSearch(ofHeld, (h) => words(h), company ? "Search companies" : "Search values", company);
  const picked = [...open, ...accepted].find((h) => h.key === pick) ?? null;

  const gone = useCallback(() => setMessage(null), []);
  const done: Done = (hit, text, undo) => {
    const next = shown[shown.findIndex((h) => h.key === hit.key) + 1] ?? null;
    setPick(next?.key ?? null);
    setMessage({ text, undo: undo && (async () => { await undo(); setPick(null); await readAgain(cache); }) });
    return readAgain(cache);
  };
  return (
    <HubPage title={rule.title} above={ABOVE}>
      <div className="dr-status">
        <div>
          <h2>{`${num(total)} of ${num(rule.of ?? 0)} ${rule.counted} ${rule.level === "error" ? "break this rule" : "miss it"}`}</h2>
          <p>{rule.why}</p>
        </div>
      </div>
      {company && (
        <div className="dc-tools">
          <Choice part={part} onPart={(p) => { setPart(p); setPick(null); }} open={open.length} accepted={accepted.length} />
          <HeldMenu hits={inPart as CompanyHit[]} held={held} onHeld={(h) => { setHeld(h); setPick(null); }} />
        </div>
      )}
      {total > MOST && <p className="muted">The first {num(MOST)} of {num(total)} are shown.</p>}
      {search}
      <div className="scroll-box dc-scroll">
        <table className="co-table dh-table dc-hits phone-rows" data-kind={company ? "co" : "value"}>
          <thead><tr>{heads(rule, part).map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>
            {shown.map((hit) => (
              <tr key={keyOf(hit)} aria-selected={hit.key === pick} onClick={(e) => { if (!(e.target as HTMLElement).closest("a, button")) setPick(hit.key); }}>
                <Cells rule={rule} hit={hit} part={part} onPick={() => setPick(hit.key)} />
              </tr>
            ))}
            {shown.length === 0 && <tr data-still=""><td colSpan={5} className="muted">{part === "accepted" ? "Nothing is accepted yet." : "Nothing left here."}</td></tr>}
          </tbody>
        </table>
      </div>
      <Undo message={message} onGone={gone} />
      {picked && <HitPanel key={picked.key} rule={rule} hit={picked} accepted={part === "accepted"} mayPrepare={mayPrepare} onDone={done} onClose={() => setPick(null)} />}
    </HubPage>
  );
}

const words = (h: Hit) => Object.values(h).flatMap((v) => (Array.isArray(v) ? v : [v])).filter((v) => typeof v === "string" || typeof v === "number").join(" ");

function heads(rule: Rule, part: Part): string[] {
  if (isCompanyRule(rule)) return ["Company", "Country", rule.id === "company_has_sector" ? "Number" : "Known from", "Held in", ...(part === "accepted" ? ["Reason"] : [])];
  if (isValueRule(rule)) return ["Company", "Field", "Period", "Value", "Status"];
  return rule.id === "field_has_definition" ? ["Field"] : ["Link", "From", "To"];
}

function Cells({ rule, hit, part, onPick }: { rule: Rule; hit: Hit; part: Part; onPick: () => void }) {
  if (isCompanyRule(rule)) {
    const c = hit as CompanyHit;
    return (
      <>
        <td data-name><button type="button" className="link-button" onClick={onPick}>{c.name}</button></td>
        <td data-label="Country">{c.country ?? "–"}</td>
        {rule.id === "company_has_sector" ? <td data-label="Number" className="mono">{c.number ?? "–"}</td> : <td data-label="Known from">{knownFrom(c)}</td>}
        <td data-label="Held in">{c.held_in.join(", ") || NOT_HELD}</td>
        {part === "accepted" && <td data-label="Reason">{c.reason}</td>}
      </>
    );
  }
  if (isValueRule(rule)) {
    const v = hit as ValueHit;
    return (
      <>
        <td data-name><button type="button" className="link-button" onClick={onPick}>{v.name}</button></td>
        <td data-label="Field">{v.field}</td><td data-label="Period">{v.period_end ?? "–"}</td><td data-label="Value">{valueText(v)}</td><td data-label="Status">{v.status}</td>
      </>
    );
  }
  if (rule.id === "field_has_definition") return <td data-name><button type="button" className="link-button" onClick={onPick}>{hit.key}</button></td>;
  const l = hit as LinkHit;
  return <><td data-name><button type="button" className="link-button" onClick={onPick}>{l.relation}</button></td><td data-label="From">{l.from}</td><td data-label="To">{l.to}</td></>;
}

function Choice({ part, onPart, open, accepted }: { part: Part; onPart: (p: Part) => void; open: number; accepted: number }) {
  return (
    <fieldset className="seg co-scope">
      <legend className="visually-hidden">Which companies</legend>
      {([["open", "Open", open], ["accepted", "Accepted", accepted]] as const).map(([id, label, n]) => (
        <label key={id}><input type="radio" name="dc-part" checked={part === id} onChange={() => onPart(id)} />{label} <span className="muted">{num(n)}</span></label>
      ))}
    </fieldset>
  );
}

/** The menu `Held in`: every portfolio of the list with its number, and the companies that are held nowhere. */
function HeldMenu({ hits, held, onHeld }: { hits: CompanyHit[]; held: string; onHeld: (held: string) => void }) {
  const portfolios = [...new Set(hits.flatMap((h) => h.held_in))].sort((a, b) => a.localeCompare(b));
  const notHeld = hits.filter((h) => h.held_in.length === 0).length;
  return (
    <label className="dc-held">Held in
      <select value={held} onChange={(e) => onHeld(e.target.value)}>
        <option value="all">All {num(hits.length)}</option>
        {portfolios.map((p) => <option key={p} value={p}>{p} {num(hits.filter((h) => h.held_in.includes(p)).length)}</option>)}
        <option value={NOT_HELD}>{NOT_HELD} {num(notHeld)}</option>
      </select>
    </label>
  );
}
