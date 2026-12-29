import { EmptyCard } from "../../../components/EmptyCard";
import { LoadError } from "../../../components/LoadError";
import { isNotFound } from "../../../lib/apiError";
import { ListWindow, Loading } from "../../../pages/theme-builder/parts";
import { useReportedTariffs, type ReportedTariffs as Reported } from "./api";
import { number, type Risks } from "./model";
import { HOME, Report, companyHref } from "./parts";

/** The category whose costs many companies state themselves. */
export const TARIFFS = "tariffs";
type Cost = Reported["costs"][number];
const ofAll = (part: number | null) => (part === null ? "–" : `${number(part * 100, 1)}%`);

/** What tariffs cost the companies, by their own account, beside their own year. */
export function ReportedTariffs({ risks }: { risks: Risks }) {
  const { data, isError, error } = useReportedTariffs();
  if (isNotFound(error)) return <EmptyCard title="Not read yet" text="This collection is older than this page. Collect again, then ARP also looks for the amounts."><a className="button-link" href={HOME}>Open Collection</a></EmptyCard>;
  if (!data) return isError ? <LoadError what="The reported costs" error={error} /> : <Loading />;
  if (!data.costs.length && !data.cash.length) return <EmptyCard title="No amounts found" text="None of these companies states in its annual report what tariffs cost it, or the rule did not find it." />;
  const nameOf = (row: { company: number }) => risks.companies[row.company].name;
  return (
    <>
      <p>{data.costs.length} of {risks.companies.length} companies state what tariffs cost them. The same amount means something different to each of them.</p>
      <section className="tb-section">
        <h2>Cost in a year</h2>
        <ListWindow rows={data.costs} name={nameOf} find="Find a company">{(shown) => (
          <table className="tb-table" aria-label="Reported tariff cost">
            <thead><tr><th>Company</th><th className="tb-number">Cost</th><th className="tb-number rs-wide">Share of revenue</th><th className="tb-number cr-w-lost">Lost operating income</th></tr></thead>
            <tbody>{shown.map((c) => (
              <tr key={c.company}>
                <td><a href={companyHref(risks.companies[c.company].company_id)}>{nameOf(c)}</a><small className="rs-under">“{c.quote}” <Report url={risks.companies[c.company].url} quote={c.quote} /></small></td>
                <td className="tb-number">{number(c.usd_m)}</td>
                <td className="tb-number rs-wide">{ofAll(c.revenue_share)}</td>
                <td className="tb-number"><Income of={c} /></td>
              </tr>
            ))}</tbody>
          </table>
        )}</ListWindow>
        <p className="muted">USD m. The share of revenue is how much higher prices would have to be to cover the cost. Lost operating income is the cost as a share of what the company would have earned without it; it looks large when the year was weak for another reason, such as a write-down.</p>
        <p className="muted">Some companies state the cost before countermeasures, some after them, some only the increase over the year before. The sentence says which.</p>
      </section>
      {data.cash.length > 0 && (
        <section className="tb-section">
          <h2>Paid and refunded</h2>
          <p>Tariffs also tie up cash: they are paid at the border, and a refund comes months later.</p>
          <div className="cr-window" tabIndex={0} role="region" aria-label="Paid and refunded"><ul className="cr-quotes">{data.cash.map((c) => <li key={c.company}><a href={companyHref(risks.companies[c.company].company_id)}>{nameOf(c)}</a><blockquote>{c.quote}</blockquote><Report url={risks.companies[c.company].url} quote={c.quote}>Annual report</Report></li>)}</ul></div>
        </section>
      )}
      <p className="cr-foot">Found by a rule in the whole annual report, not by a model. Forecasts and amounts in other currencies are left out, so a company can be missing here.</p>
    </>
  );
}

function Income({ of }: { of: Cost }) {
  if (of.operating_income === null) return <>–<small className="rs-under">not reported</small></>;
  return <>{of.income_share === null ? "Loss" : ofAll(of.income_share)}<small className="rs-under">{number(of.operating_income)} left in {of.year}</small></>;
}
