import { WorkspaceDrawing } from "./WorkspaceDrawing";
import { ORDERED_WORKSPACES, homeRows } from "../lib/home";
import { itemTitle } from "../lib/itemTitle";
import { stepHref, type Workspace } from "../lib/processes";
import { ACTIVE_STATUSES, dayMonth } from "../lib/runs";
import { stepCount, stepState, type Activity, type StepState } from "../lib/workspaceCard";
import type { ReviewItem, RunManifest, StewardshipFlow } from "../types";

const CHIPS = 2;
const STEP_NOTE: Partial<Record<StepState, string>> = { wait: "waits for you" };

type Props = {
  runs: RunManifest[] | null;
  items: ReviewItem[];
  flow: StewardshipFlow | null;
  activity: Activity | null;
  /** Stewardship decisions and ballots that wait; they have no date, so they show as a count. */
  stewardship: number;
  /** False until the runs (and, for StewardIQ, the house flow) have loaded: the drawing then stays plain. */
  known: boolean;
  onChoose: (item: ReviewItem) => void;
};

/** The process the row shows: the first with a running step, else the first with a waiting one, else the first. */
function shownProcess(w: Workspace, state: (step: Workspace["processes"][number]["steps"][number]) => StepState) {
  const has = (s: StepState) => w.processes.find((p) => p.steps.some((x) => !x.planned && state(x) === s));
  return has("now") ?? has("wait") ?? w.processes[0];
}

function WorkspaceRow({ w, runs, items, flow, activity, stewardship, known, onChoose }: Props & { w: Workspace }) {
  const state = (step: Parameters<typeof stepState>[0]) => (runs ? stepState(step, runs, flow, activity) : "idle");
  const process = shownProcess(w, state);
  const extra = w.processes.length - 1;
  const { rows, total } = homeRows(items, runs ?? [], w.id);
  const running = !!runs?.some((r) => ACTIVE_STATUSES.has(r.status) && w.runTypes.includes(r.run_type));
  // Stewardship decisions wait in StewardIQ only.
  const steward = w.id === "stewardiq" ? stewardship : 0;
  const waits = total > 0 || steward > 0;
  const created = new Map((runs ?? []).map((r) => [r.run_id, r.created_at]));
  return (
    <li className="ws-row">
      <div className="ws-who">
        <span className="ws-fig"><WorkspaceDrawing id={w.id} accent={running ? "now" : waits ? "wait" : null} known={known} fit /></span>
        <div>
          <a className="ws-name" href={`#/${w.id}`}>{w.name}</a>
          <p>{w.purpose.replace(/\.$/, "")}</p>
        </div>
      </div>
      <div className="ws-process">
        <p className="ws-process-title">{process.title}{extra > 0 && <span> +{extra} {extra === 1 ? "process" : "processes"}</span>}</p>
        <ol className="ws-chain">
          {process.steps.map((step) => {
            const st = step.planned ? "planned" : state(step);
            const count = st === "now" ? stepCount(step, runs) : null;
            const note = st === "now" ? `agent working${count ? `, ${count}` : ""}` : STEP_NOTE[st as StepState];
            return (
              <li key={step.label} className={st}>
                <i aria-hidden="true" />
                {step.planned ? <span>{step.label}</span> : <a href={stepHref(step)}>{step.label}</a>}
                {note && <small>{note}</small>}
              </li>
            );
          })}
        </ol>
      </div>
      <div className="ws-waits">
        {total > 0 ? (
          <>
            <p className="ws-waits-count">{total} {total === 1 ? "waits" : "wait"} for you</p>
            <div className="ws-chips">
              {rows.slice(0, CHIPS).map((item) => (
                <button key={`${item.run_id}/${item.item_key}`} type="button" className="ws-chip" onClick={() => onChoose(item)}>
                  <i aria-hidden="true" />
                  <span>{itemTitle(item)}</span>
                  <time>{created.has(item.run_id) ? dayMonth(created.get(item.run_id)!) : "—"}</time>
                </button>
              ))}
              {total > CHIPS && <a href={`#/${w.id}`}>+{total - CHIPS}</a>}
            </div>
          </>
        ) : steward === 0 && <p className="ws-waits-none">Nothing waits</p>}
        {steward > 0 && (
          <a className="ws-waits-steward" href="#/stewardship">{steward} stewardship {steward === 1 ? "decision" : "decisions"}</a>
        )}
      </div>
    </li>
  );
}

/** The five workspaces as ruled rows on Home (spec app-a1b-layout, slice 1): who, the process chain, and what waits. */
export function WorkspaceRows(props: Props) {
  return (
    <section className="ws-rows" aria-labelledby="home-ws-title">
      <div className="home-title">
        <h2 id="home-ws-title">Workspaces</h2>
        <ul className="ws-legend" aria-label="Legend">
          <li className="done">done</li>
          <li className="now">agent working</li>
          <li className="wait">waits for you</li>
        </ul>
      </div>
      <ul className="ws-list">
        {ORDERED_WORKSPACES.map((w) => <WorkspaceRow key={w.id} w={w} {...props} />)}
      </ul>
    </section>
  );
}
