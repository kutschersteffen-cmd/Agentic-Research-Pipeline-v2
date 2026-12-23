import type { S } from "../../../types";
import type { HubState } from "./api";

type Point = S["HubPoint"];

/** Where a point is solved, with the words on its button. */
function solutionsOf(point: Point, state: HubState): [label: string, href: string][] {
  if (point.kind === "missing_holdings") {
    const portfolio = point.point_id.slice("missing_holdings:".length);
    const query = new URLSearchParams({ source: portfolio, ...(state.as_of ? { date: state.as_of } : {}) });
    return [["Load file", `#/feeds/load/holdings?${query}`], ["Accept with a reason", "#/dataHub"]];
  }
  if (point.kind === "unmatched") return [["Match", "#/securityMaster"]];
  return [["Open", "#/dataHub"]];
}

/** The points that stop the release, each with the way to solve it. */
export function StopPoints({ points, state, mayPrepare }: { points: Point[]; state: HubState; mayPrepare: boolean }) {
  return (
    <section className="wb-section" aria-label="What stops the release">
      <h2>{points.length === 1 ? "1 point stops the release" : `${points.length} points stop the release`}</h2>
      <ul className="dr-list">
        {points.map((point) => (
          <li key={point.point_id} data-needs-you={mayPrepare || undefined}>
            <span>{point.title}{point.detail && <small>{point.detail}</small>}</span>
            {mayPrepare && <span className="wg-actions">{solutionsOf(point, state).map(([label, href]) => <a key={label} className="button-link secondary" href={href}>{label}</a>)}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
