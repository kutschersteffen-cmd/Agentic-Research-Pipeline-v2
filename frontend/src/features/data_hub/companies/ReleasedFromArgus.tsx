import { useQuery } from "@tanstack/react-query";
import { reviewHref } from "../../../lib/argusFlow";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { lacksHoldingsAccess } from "../portfolios/queries";
import { releasedValuesQuery } from "../release/api";
import type { OpenSource } from "./CompanyPage";
import { valueText } from "./ledgerFormat";
import { GAP } from "../../../lib/gap";

type Released = S["ReleasedValue"];

/** A year such as `Net zero year` stays 2045, without the comma of an amount. */
const isYear = (value: unknown) => Number.isInteger(value) && Number(value) >= 1900 && Number(value) <= 2100;
const shownValue = ({ value, unit }: Released) => (value === null ? "Not disclosed" : !unit && isYear(value) ? String(value) : valueText(value, unit));

/** A row of a field with several rows is named with its object. */
const titleOf = (v: Released) => (v.item ? `${v.field}: ${v.item}` : v.field);

/** The values Argus projects handed over and an approver released, each with the page it was read on; nothing without any. */
export function ReleasedFromArgus({ company, name, openSource }: { company: string; name: string; openSource: OpenSource }) {
  const query = useQuery(releasedValuesQuery({ company }));
  const values = query.data ?? [];
  const { shown, search } = useListSearch(values, (v) => `${v.project} ${v.field} ${v.item ?? ""} ${v.year}`, "Search released values");
  if (lacksHoldingsAccess(query.error) || (!query.isError && values.length === 0)) return null;
  return (
    <section className="wb-section" aria-label="Released from Argus">
      <h2>Released from Argus</h2>
      {query.isError ? <p className="error-text">The released values could not be loaded.</p> : (
        <>
          {search}
          <div className="table-wrap">
            <table className="data-table pf-table pf-figures released-table">
              <thead><tr><th>Field</th><th>Project</th><th>Year</th><th className="r">Value</th><th className="r">Page</th></tr></thead>
              <tbody>
                {shown.map((v) => (
                  <tr key={`${v.project_id}/${v.field_id}/${v.year}/${v.item_key}`}>
                    <td>{v.field}{v.item && <small className="muted released-item">{v.item}</small>}</td>
                    <td>{v.project}</td>
                    <td>{v.year}</td>
                    <td className="r">{shownValue(v)}</td>
                    <td className="r"><button type="button" className="link-button" title={`Source of ${titleOf(v)}`} onClick={() => openSource({ title: titleOf(v), detail: name, node: () => <Source value={v} /> })}>{v.page ?? "Source"}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function Source({ value }: { value: Released }) {
  return (
    <div className="released-source">
      <p>{`${shownValue(value)}, ${value.year}`}</p>
      {value.quote && <blockquote className="released-quote">{value.quote}</blockquote>}
      <p className="muted">{[value.page !== null && `Page ${value.page}`, `${value.project}, version ${value.version}`].filter(Boolean).join(GAP)}</p>
      <p><a href={reviewHref(value.run_id, value.item_key)}>Open in Argus View</a></p>
    </div>
  );
}
