import { useRef, useState, type FocusEvent } from "react";
import { runHref, runName, runProgress, workspaceOf } from "../../lib/runningNow";
import { runEndText } from "../../lib/useRunWatch";
import { clock } from "../../lib/runs";
import { useAway } from "../../lib/useAway";
import type { RunManifest } from "../../types";
import { Icon } from "../Icon";
import { QuietRun } from "../QuietRun";
import { Progress } from "../ui/Progress";

/** What works in the background, on every page: the last place of the rail, there only while a run goes or after one ended. It is the last one,
 * so nothing moves when it comes. The list says of each run what it is, how far it is and when it went quiet. */
export function RunningNow({ running, ended }: { running: RunManifest[]; ended: RunManifest[] }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useAway(open, box, setOpen);
  if (running.length + ended.length === 0) return null;
  const failed = ended.some((r) => r.status === "failed");
  const [word, icon] = running.length > 0 ? [`${running.length} running`, null] : failed ? ["Failed", "Failed"] as const : ["Finished", "Approve"] as const;
  const onBlur = (e: FocusEvent) => {
    if (e.relatedTarget && !box.current?.contains(e.relatedTarget)) setOpen(false);
  };
  return (
    <div className="wb-rail-runs" ref={box} onBlur={onBlur}>
      <button type="button" className="wb-spot" data-icon-name={open ? undefined : word} aria-label={`${word}, background work`} aria-expanded={open} title="What ARP works on" onClick={() => setOpen(!open)}>
        <span className={`wb-icon${icon ? "" : " loading"}`}>{icon && <Icon name={icon} />}</span>
        <span className="wb-label">{word}</span>
      </button>
      {open && (
        <div className="wb-menu-pop wb-runs-pop" role="group" aria-label="Background work" onClick={(e) => (e.target as HTMLElement).closest("a") && setOpen(false)}>
          {running.length > 0 && <h2>Running now</h2>}
          {running.length > 0 && <ul>{running.map((r) => <Running key={r.run_id} run={r} />)}</ul>}
          {running.length > 0 && <p>You can leave the page. The work goes on, and ARP tells you here when it is over.</p>}
          {ended.length > 0 && <h2>Ended</h2>}
          {ended.length > 0 && <ul>{ended.map((r) => <li key={r.run_id}><a href={runHref(r)}><b>{runName(r)}</b><span>{runEndText(r).slice(runName(r).length + 1)}, {clock(r.updated_at)}</span></a></li>)}</ul>}
        </div>
      )}
    </div>
  );
}

function Running({ run }: { run: RunManifest }) {
  const { percent, text } = runProgress(run);
  const where = workspaceOf(run)?.name;
  return (
    <li>
      <a href={runHref(run)}>
        <b>{runName(run)}</b>
        {where && <span>{where}</span>}
        {run.company_count > 0 ? <Progress percent={percent}>{text}</Progress> : <span>{text}</span>}
        <QuietRun run={run} />
      </a>
    </li>
  );
}
