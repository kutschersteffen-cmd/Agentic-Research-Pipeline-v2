import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { EmptyCard } from "../../../components/EmptyCard";
import { Icon } from "../../../components/Icon";
import { detailOf } from "../../../lib/board";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { yearOf } from "../desk/engagementList";
import { newReportPath } from "../desk/reports/reports";
import { Switch } from "../voting/Switch";
import { downloadVoiceCsv, type Goal } from "./api";
import { GoalDialog } from "./GoalDialog";
import { Mark } from "./Mark";
import { classOf, classText, CRITERIA, GOAL_TYPES, GRID_LEVELS, inCell, levelText, ROLE_GROUPS, ROLE_WORDS, type Cell, type RoleGroup } from "./voice";

function Criteria() {
  return (
    <section aria-labelledby="vo-criteria">
      <h2 id="vo-criteria">Criteria <span className="muted">The highest one met is the level that is certain.</span></h2>
      <table className="vo-table vo-criteria">
        <thead><tr><th scope="col">Criterion and level</th><th scope="col">Met when</th></tr></thead>
        <tbody>{CRITERIA.map((c) => <tr key={c.id}><th scope="row">{c.name}<small>{c.words}</small></th><td>{c.when}</td></tr>)}</tbody>
      </table>
    </section>
  );
}

type GridProps = { goals: Goal[]; role: RoleGroup; onRole: (role: RoleGroup) => void; cell: Cell | null; onCell: (cell: Cell | null) => void };

/** The class of the FIR grid per level and goal type; a field filters the list to its goals, and a second click shows all again. */
function ClassGrid({ goals, role, onRole, cell, onCell }: GridProps) {
  const untyped = goals.filter((g) => !g.goal_type).length;
  const field = (c: Cell) => {
    const name = classOf(c.level, c.type, role);
    const count = goals.filter((g) => inCell(g, c, role)).length;
    const on = cell?.level === c.level && cell.type === c.type;
    return (
      <td key={c.type}>
        <button type="button" aria-pressed={on} aria-label={`Level ${c.level}, ${c.type}: ${name}, ${count === 1 ? "1 goal" : `${count} goals`}`} onClick={() => onCell(on ? null : c)}>
          {name}{count > 0 && <b>{count}</b>}
        </button>
      </td>
    );
  };
  return (
    <section aria-labelledby="vo-grid">
      <h2 id="vo-grid">Class by level and goal type</h2>
      <Switch label="Role" options={ROLE_GROUPS} value={role} onChange={onRole} />
      <table className="vo-table vo-grid">
        <thead><tr><th scope="col">Level</th>{GOAL_TYPES.map((type) => <th key={type} scope="col">{type}</th>)}</tr></thead>
        <tbody>{GRID_LEVELS.map((level) => <tr key={level}><th scope="row">Level {level}</th>{GOAL_TYPES.map((type) => field({ level, type }))}</tr>)}</tbody>
      </table>
      <p className="muted">{role === "passive" && "Passive support cannot reach level 4 or 5. "}{untyped > 0 && (untyped === 1 ? "1 goal has no goal type yet." : `${untyped} goals have no goal type yet.`)}</p>
    </section>
  );
}

const LIST_CRITERIA = [...CRITERIA].reverse();

function GoalRow({ goal, onOpen }: { goal: Goal; onOpen: () => void }) {
  return (
    <tr onClick={onOpen}>
      <td className="vo-company"><button type="button" className="link-button" onClick={(e) => { e.stopPropagation(); onOpen(); }}>{goal.company}</button></td>
      <td className="vo-goal">{goal.goal}<small>{goal.goal_type ?? "No goal type"}, {ROLE_WORDS[goal.role].toLowerCase()}</small></td>
      {LIST_CRITERIA.map((c) => <td key={c.id} className="vo-state" data-short={c.short}><Mark state={goal.criteria[c.id]} of={c.short} /></td>)}
      <td className="vo-level">{levelText(goal)}{goal.missing && <small className="dk-amber">{goal.missing}</small>}</td>
      <td className="vo-class">{classText(goal)}</td>
    </tr>
  );
}

function Download() {
  const download = useMutation({ mutationFn: downloadVoiceCsv });
  return (
    <>
      <button type="button" className="wg-button" disabled={download.isPending} aria-busy={download.isPending} onClick={() => download.mutate()}><Icon name="Download" />Download CSV</button>
      {download.isError && <span className="error-text" role="alert">{detailOf(download.error)}</span>}
    </>
  );
}

function openText(goals: Goal[]): string {
  const open = goals.filter((g) => g.open).length;
  if (open === 0) return "";
  return `${open === goals.length ? "All goals are" : open === 1 ? "1 goal is" : `${open} goals are`} open. A level goes into a report once its goal is closed.`;
}

/** The tab `Engagements`: the criteria, the class grid and every goal with the criteria it meets. */
export function VoiceGoals({ goals, requests }: { goals: Goal[]; requests: S["RequestOut"][] }) {
  const sees = useMe()?.roles?.includes("holdings_reader") ?? false;
  const [role, setRole] = useState<RoleGroup>("bilateral");
  const [cell, setCell] = useState<Cell | null>(null);
  const [show, setShow] = useState<"all" | "needs">("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const needing = goals.filter((g) => g.missing);
  const picked = (show === "needs" ? needing : goals).filter((g) => !cell || inCell(g, cell, role));
  const extra = (
    <>
      <Switch label="Show" options={{ all: "All", needs: `Needs data, ${needing.length}` }} value={show} onChange={setShow} />
      <span className="vo-end">{sees && <a className="wg-button" href={newReportPath(yearOf(null), "voice")}>Client report</a>}<Download /></span>
    </>
  );
  const { shown, search } = useListSearch(picked, (g) => [g.company, g.goal, g.theme, g.goal_type, g.level_name, g.voice_class].join(" "), "Company or goal", true, "Nothing matches.", extra);
  if (goals.length === 0) return <EmptyCard title="No goals yet" text="Every goal of an engagement stands here with the criteria it meets."><a className="wg-button" href="#/engagements/new">New engagement</a></EmptyCard>;
  return (
    <>
      <div className="vo-top"><Criteria /><ClassGrid goals={goals} role={role} onRole={(r) => { setRole(r); setCell(null); }} cell={cell} onCell={setCell} /></div>
      <h2>Engagements <span className="muted">{openText(goals)}</span></h2>
      {search}
      <div className="scroll-box vo-goals" tabIndex={0} role="region" aria-label="Engagements">
        {picked.length === 0 ? <p className="muted">None here. <button type="button" className="link-button" onClick={() => { setCell(null); setShow("all"); }}>Show all</button></p> : (
          <table className="vo-table vo-list">
            <thead><tr><th scope="col">Company</th><th scope="col">Goal</th>{LIST_CRITERIA.map((c) => <th key={c.id} scope="col" className="vo-state">{c.short}</th>)}<th scope="col">Level</th><th scope="col">Class</th></tr></thead>
            <tbody>{shown.map((g) => <GoalRow key={g.objective_id} goal={g} onOpen={() => setOpenId(g.objective_id)} />)}</tbody>
          </table>
        )}
      </div>
      <p className="vo-legend muted"><span><Mark state="yes" />Yes</span><span><Mark state="no" />No</span><span><Mark state="no_data" />No data, a field is empty</span></p>
      {goals.some((g) => g.simulated) && <p className="muted">Some entries are example data.</p>}
      {openId && <GoalDialog id={openId} requests={requests} onClose={() => setOpenId(null)} />}
    </>
  );
}
