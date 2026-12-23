import { averageOf, filedShare, shareOf, type Company } from "./company";
import { FILED, totals, type Selected } from "./cube";
import type { Page, Widget } from "./layouts";
import { count, percent } from "./names";

const FIGURES = ["Meetings", "Items voted", "Against management", "Share against"];
const FUND_VOTES = "Fund votes";
const SAME_MEETINGS = "Index fund, same meetings";
/** The key figures a page can show. */
export const keyFiguresOf = (page: Page) => [...FIGURES, page === "company" ? SAME_MEETINGS : FUND_VOTES];

const share = (value: number | null) => (value === null ? "–" : percent(value));

/** `year`: the chosen years, for the average a company is compared with. */
export function KeyFigures({ widget, selected, company, year }: { widget: Widget; selected: Selected; company?: Company; year?: string[] }) {
  const c = totals(selected);
  const own = shareOf(c);
  const average = company ? averageOf(selected.votes, company, year) : null;
  const apart = own !== null && average !== null ? own - average : null;
  const values: Record<string, { value: string; hint?: string }> = {
    "Meetings": { value: count(c.meetings) }, "Items voted": { value: count(c.items) }, "Against management": { value: count(c.against) },
    "Share against": { value: share(own), ...(apart !== null && { hint: `${apart < 0 ? "−" : "+"}${Math.abs(apart).toFixed(1)} points to our average` }) },
    [FUND_VOTES]: { value: count(c.fundVotes), hint: "funds × meetings" },
    ...(company && { [SAME_MEETINGS]: { value: company.source === FILED ? "–" : share(filedShare(selected.votes, company, selected)) } }),
  };
  const shown = keyFiguresOf(company ? "company" : "overview").filter((name) => !widget.hide.includes(name));
  if (!shown.length) return <p className="wg-note">Every figure is hidden. Choose one under Edit widget.</p>;
  return (
    <dl className="va-figures">
      {shown.map((name) => <div key={name}><dt>{name}</dt><dd>{values[name].value}</dd>{values[name].hint && <dd className="va-hint">{values[name].hint}</dd>}</div>)}
    </dl>
  );
}
