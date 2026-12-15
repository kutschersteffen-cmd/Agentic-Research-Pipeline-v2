import type { ReactNode } from "react";
import type { S } from "../../../types";
import { useCompanyGroups } from "./useCompanyGroups";
import { useCompanyRatings, useLedgerTab } from "./companyQueries";
import { SERIES_LABEL, valueText } from "./ledgerFormat";

type Row = S["ValueRow"];
const CLOSED = /closed|complete|done|withdrawn/i;

/** A line through a series' values, oldest to newest; nothing for fewer than two. */
function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const [lo, hi] = [Math.min(...values), Math.max(...values)];
  const points = values.map((v, i) => `${(i / (values.length - 1)) * 80},${hi === lo ? 8 : 16 - ((v - lo) / (hi - lo)) * 16}`).join(" ");
  return <svg className="wb-spark" width="80" height="16" viewBox="0 0 80 16" role="img" aria-label={`${values.length} years`}><polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>;
}

const Section = ({ title, children }: { title: string; children: ReactNode }) => <section className="wb-section"><h2>{title}</h2>{children}</section>;

/** Values: the Trends series, one row each with its latest value, fiscal year and a sparkline where the ledger has more than one year. */
function Values({ company }: { company: string }) {
  const trends = useLedgerTab(company, "trends");
  const series = (trends.data?.content as Partial<S["TrendsContent"]> | undefined)?.series ?? {};
  const rows = Object.entries(series).flatMap(([key, list]) => {
    const found = (Array.isArray(list) ? list : []).filter((r): r is Row => !!r && typeof r.value === "number");
    return found.length ? [{ key, latest: found[found.length - 1], values: found.map((r) => r.value as number) }] : [];
  });
  if (trends.isError) return <p className="error-text" role="alert">{trends.error.message}</p>;
  if (rows.length === 0) return <p className="muted">{trends.isPending ? "Loading…" : "No values yet."}</p>;
  return (
    <table className="wb-table">
      <caption className="visually-hidden">Values</caption>
      <thead><tr><th scope="col">Value</th><th scope="col">Latest</th><th scope="col">Year</th><th scope="col">Trend</th></tr></thead>
      <tbody>
        {rows.map(({ key, latest, values }) => (
          <tr key={key}>
            <td>{SERIES_LABEL[key] ?? key}</td>
            <td className="mono">{valueText(latest.value, latest.unit)}</td>
            <td className="mono">{latest.fy != null ? `FY${latest.fy}` : "—"}</td>
            <td><Sparkline values={values} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Connections: the groups that hold the company, the holders the ledger names, and its open engagements. */
function Connections({ head }: { head: S["LedgerHead"] }) {
  const groups = useCompanyGroups();
  const holdings = useLedgerTab(head.id, "holdings");
  const stewardship = useLedgerTab(head.id, "stewardship");
  const inGroups = groups.all.filter((g) => g.members?.includes(head.id));
  const holders = (holdings.data?.content as Partial<S["HoldingsContent"]> | undefined)?.holders ?? [];
  const open = ((stewardship.data?.content as Partial<S["StewardshipContent"]> | undefined)?.engagements ?? []).filter((e) => !CLOSED.test(e.status ?? ""));
  if (!inGroups.length && !holders.length && !open.length) return <p className="muted">No connections yet.</p>;
  return (
    <ul className="wb-lines">
      {inGroups.map((g) => <li key={g.group_id ?? g.name}><span>Group</span><a href={g.kind === "companies" ? `#/companies?group=${encodeURIComponent(g.group_id ?? "")}` : "#/portfolios"}>{g.name}</a></li>)}
      {holders.map((h) => <li key={`${h.kind}:${h.holder_id}`}><span>Held by</span><span className="mono">{h.holder_id}</span><span className="muted">{h.kind}{h.weight_pct != null ? ` · ${h.weight_pct.toFixed(2)}%` : ""}</span></li>)}
      {open.map((e) => <li key={e.engagement_id}><span>Engagement</span><a href="#/engagements">{e.theme ?? e.engagement_id}</a><span className="muted">{e.status ?? "—"}</span></li>)}
    </ul>
  );
}

/** The Overview tab: Values, Ratings, Notes and Connections. */
export function CompanyOverview({ head }: { head: S["LedgerHead"] }) {
  const ratings = useCompanyRatings(head);
  return (
    <>
      <Section title="Values"><Values company={head.id} /></Section>
      <Section title="Ratings">
        {ratings.data?.length ? (
          <ul className="wb-lines">
            {ratings.data.map((r) => (
              <li key={r.rating_id}><a href={`#/argus/ratings/${encodeURIComponent(r.rating_id)}`}>{r.name}</a><span className="mono">{r.letter}</span><span className="muted">version {r.version}{r.provisional ? " · provisional" : ""}</span></li>
            ))}
          </ul>
        ) : <p className="muted">{ratings.isPending ? "Loading…" : "No ratified rating covers this company."}</p>}
      </Section>
      <Section title="Notes"><p className="muted">No notes yet.</p></Section>
      <Section title="Connections"><Connections head={head} /></Section>
    </>
  );
}
