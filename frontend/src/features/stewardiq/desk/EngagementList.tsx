import { EmptyCard } from "../../../components/EmptyCard";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { isLate } from "../../data_hub/companies/stewardshipPage";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import { Switch } from "../voting/Switch";
import { DeskSearch } from "./DeskSearch";
import { useVotesToCheck } from "./engagementApi";
import { engagementPath, goalText, newEngagementPath, OUR_PARTS, RESULTS, type Row, type State } from "./engagements";
import { StageDots } from "./StageDots";

type Leads = "all" | "mine";
type Shown = "all" | "escalated" | "votes";

function Marks({ escalated, vote }: { escalated: boolean; vote: boolean }) {
  if (!escalated && !vote) return null;
  return <small>{escalated && "Escalated"}{escalated && vote && " · "}{vote && <span className="dk-amber">Vote to check</span>}</small>;
}

/** `data-none` marks a cell without a value: a phone has no column heads, so the bare dash is left out there. */
function OpenCells({ row: e, has }: { row: Row; has: (column: string) => boolean }) {
  const due = e.next_step?.due ?? null;
  return (
    <>
      <td className="dk-wide">{e.theme}</td>
      <td data-none={e.step ? undefined : ""}>{e.step ? <StageDots stage={e.step} /> : "—"}</td>
      {has("Next step") && <td className="dk-of" data-none={e.no_reply_days !== null || e.next_step ? undefined : ""}>{e.no_reply_days !== null ? <span className="dk-amber">No reply for {e.no_reply_days} days</span> : e.next_step?.text ?? "—"}</td>}
      {has("Due") && <td className={isLate(due) ? "dk-amber dk-day" : "dk-day"} data-none={due ? undefined : ""}>{due ? dayMonth(due) : "—"}</td>}
      {has("Lead") && <td className="dk-wide dk-who-leads">{e.lead || "—"}</td>}
    </>
  );
}

function ClosedCells({ row: e }: { row: Row }) {
  return (
    <>
      <td data-none={e.result ? undefined : ""}>{e.result ? RESULTS[e.result] : "—"}</td>
      <td className="dk-of" data-none={e.our_part ? undefined : ""}>{e.our_part ? OUR_PARTS[e.our_part] : "—"}</td>
      <td className="dk-day" data-none={e.closed_on ? undefined : ""}>{e.closed_on ? dayMonth(e.closed_on) : "—"}</td>
    </>
  );
}

const COLUMNS: Record<State, string[]> = {
  open: ["Company", "Goal", "Theme", "Stage", "Next step", "Due", "Lead"],
  closed: ["Company", "Goal", "Result", "Our part", "Closed on"],
};

/** What a column needs to be worth its room: one row with a value. A column that is not named here always shows. */
const FILLED: Partial<Record<string, (e: Row) => boolean>> = {
  "Next step": (e) => e.no_reply_days !== null || !!e.next_step,
  Due: (e) => !!e.next_step?.due,
  Lead: (e) => !!e.lead,
};

/** The tabs `Open` and `Closed` of `#/engagements`; a click opens the page of an engagement. */
export function EngagementList({ state, rows }: { state: State; rows: Row[] }) {
  const [leads, setLeads] = useState<Leads>("all");
  const [show, setShow] = useState<Shown>("all");
  const toCheck = useVotesToCheck(state === "open").data;
  const me = useMe();
  const navigate = useNavigate();
  const led = rows.filter((e) => leads === "all" || e.lead === me?.name);
  const escalated = (e: Row) => e.escalation.length > 0;
  const votes = (e: Row) => toCheck?.has(e.engagement_id) ?? false;
  const picked = show === "all" ? led : led.filter(show === "escalated" ? escalated : votes);
  const has = (column: string) => rows.some(FILLED[column] ?? (() => true)); // of all rows, so that no filter moves the columns
  const { shown, search } = useListSearch(picked, (e) => [e.company, goalText(e), e.theme, e.lead, e.step].join(" "), "Search this list");
  return (
    <>
      <div className="pf-filters dk-bar">
        <DeskSearch />
        <Switch label="Lead" options={{ all: "All", mine: "Mine" }} value={leads} onChange={setLeads} />
        {state === "open" && <Switch label="Show" options={{ all: "All", escalated: `Escalated, ${led.filter(escalated).length}`, votes: `Vote to check, ${led.filter(votes).length}` }} value={show} onChange={setShow} />}
        <span className="pf-end wg-actions"><a className="wg-button" href="#/engagements/universes">Thematic universes</a>{me?.role !== "viewer" && <a className="wg-button" href={newEngagementPath()}>New engagement</a>}</span>
      </div>
      {search}
      {picked.length === 0 && state === "closed" && show === "all" && leads === "all" ? <EmptyCard title="No closed engagement yet" text="An engagement moves here when all its goals are done." />
        : picked.length === 0 ? <p className="muted">{show !== "all" ? "None." : leads === "mine" ? "None that you lead." : "None yet."}</p> : (
        <div className="scroll-box" tabIndex={0} role="region" aria-label="Engagements">
          <table className="co-table dk-table" data-list={state}>
            <thead><tr>{COLUMNS[state].filter(has).map((name) => <th key={name} scope="col" className={state === "open" && (name === "Theme" || name === "Lead") ? "dk-wide" : undefined}>{name}</th>)}</tr></thead>
            <tbody>
              {shown.map((e) => (
                <tr key={e.engagement_id} onClick={(event) => { if (!(event.target as HTMLElement).closest("a")) void navigate(engagementPath(e.engagement_id).slice(1)); }}>
                  <td><a href={engagementPath(e.engagement_id)}>{e.company}</a></td>
                  <td className="dk-of dk-goal-cell">{goalText(e)}<Marks escalated={state === "open" && escalated(e)} vote={votes(e)} /></td>
                  {state === "open" ? <OpenCells row={e} has={has} /> : <ClosedCells row={e} />}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {picked.some((e) => e.simulated) && <p className="muted">Some entries are example data.</p>}
    </>
  );
}
