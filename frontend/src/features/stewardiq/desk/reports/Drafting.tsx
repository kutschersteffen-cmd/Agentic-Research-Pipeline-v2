import { Icon } from "../../../../components/Icon";
import { send } from "./api";
import type { Code, Report } from "./reports";
import type { Change } from "./ReportSection";

/** What ARP is doing while it writes the draft, step by step. */
export function Drafting({ report, drafting, change, mayChange }: { report: Report; drafting: NonNullable<Code["drafting"]>; change: Change; mayChange: boolean }) {
  return (
    <div className="dk-next" role="status">
      <div>
        <b className="uk-writing">{drafting.steps.length > 1 ? "ARP writes this draft" : "ARP checks the texts"}</b>
        <ol className="uk-steps">
          {drafting.steps.map((step, i) => <li key={step} data-now={i === drafting.at || undefined}>{i < drafting.at ? <Icon name="Done" /> : i === drafting.at ? <Icon name="Running" /> : <Icon name="Not started" />}{step}</li>)}
        </ol>
      </div>
      {mayChange && <button type="button" className="wg-button" disabled={change.isPending} onClick={() => change.mutate(() => send.stop(report))}><Icon name="Stop" />Stop</button>}
    </div>
  );
}
