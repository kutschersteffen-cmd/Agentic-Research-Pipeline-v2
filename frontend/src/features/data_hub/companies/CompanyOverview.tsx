import type { CSSProperties, ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { portfoliosQuery } from "../../../pages/portfolios/portfolioQueries";
import type { S } from "../../../types";
import { commonCurrency, financialLines, financialsOf, keyFigures, type Cell, type FinancialLine } from "./companyFinancials";
import { useCompanyRatings, useLedgerTab, useRiskFactors, useStewardship } from "./companyQueries";
import { dateText, engagementRows, lastActivity, lastAgm, sourceNote, voteSummary } from "./companyStewardship";
import { AXIS_LABEL, SEGMENT_UNIT, filingText, inBillions, pctText, segmentName, storedText, valueText } from "./ledgerFormat";
import { useFactTrail } from "./useFactTrail";
import "./companyOverview.css";

type Head = S["LedgerHead"];
type OpenFact = (factId: number, el: HTMLElement) => void;

const OVERVIEW_AXES = ["segment", "operating_segment", "geography", "product_company"];
const LINES_PER_AXIS = 8;
const THEMES_SHOWN = 5;

function Section({ title, link, children }: { title: string; link?: [text: string, href: string]; children: ReactNode }) {
  return (
    <section className="wb-section">
      <div className="wb-title"><h2>{title}</h2>{link && <a href={link[1]}>{link[0]}</a>}</div>
      {children}
    </section>
  );
}

/** What a call that may still run, or that failed, says in place of its value: neither reads as "there is none". */
const answered = (query: { isPending: boolean; isError: boolean }, value: ReactNode): ReactNode =>
  query.isPending ? "…" : query.isError ? <span className="error-text">could not be loaded</span> : value;

const Facts = ({ rows, counts }: { rows: [label: string, value: ReactNode][]; counts?: boolean }) => (
  <dl className={counts ? "ov-facts ov-counts" : "ov-facts"}>{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || "—"}</dd></div>)}</dl>
);

function RevenueSources({ content, ledgerHref }: { content: Partial<S["SegmentsContent"]> | undefined; ledgerHref: string }) {
  const axes = OVERVIEW_AXES.flatMap((id) => content?.axes?.filter((a) => a.axis === id) ?? []);
  return (
    <Section title="Where the revenue comes from" link={axes.length ? ["All breakdowns", `${ledgerHref}?tab=segments`] : undefined}>
      {axes.length === 0 && <p className="muted">Not stored yet.</p>}
      <div className="ov-bars">
        {axes.map((axis) => {
          const billions = axis.items.some((i) => inBillions([i.value], i.unit ?? SEGMENT_UNIT));
          return (
            <div key={axis.axis}>
              <h3>{AXIS_LABEL[axis.axis]}{content?.fy != null && ` · FY${content.fy}`}</h3>
              <ul>
                {axis.items.slice(0, LINES_PER_AXIS).map((i) => (
                  <li key={i.name} style={{ "--share": `${Math.min(100, Math.max(0, i.share_pct ?? 0))}%` } as CSSProperties}>
                    <span>{segmentName(i.name, axis.axis)}</span>
                    <span className="mono" title={storedText(i.value, i.unit ?? SEGMENT_UNIT)}>
                      {[valueText(i.value, i.unit ?? SEGMENT_UNIT, billions), i.share_pct != null && pctText(i.share_pct)].filter(Boolean).join(" · ")}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
    </Section>
  );
}

const FinancialCell = ({ cell, onFact }: { cell: Cell; onFact: OpenFact }) =>
  cell.factId == null ? <>{cell.text}</> : <button type="button" className="link-button" title={cell.title} onClick={(e) => onFact(cell.factId!, e.currentTarget)}>{cell.text}</button>;

function FinancialsTable({ years, currency, lines, onFact }: { years: number[]; currency: string; lines: FinancialLine[]; onFact: OpenFact }) {
  if (!lines.length) return <p className="muted">No financials stored yet.</p>;
  return (
    <div className="scroll-box">
      <table className="co-table ov-financials" style={{ "--years": years.length } as CSSProperties}>
        <caption className="visually-hidden">Financials</caption>
        <thead><tr><th scope="col">{currency || <span className="visually-hidden">Figure</span>}</th>{years.map((y) => <th key={y} scope="col">FY{y}</th>)}</tr></thead>
        <tbody>
          {lines.map(({ label, cells }) => (
            <tr key={label}><th scope="row">{label}</th>{cells.map((c, i) => <td key={years[i]} className="mono"><FinancialCell cell={c} onFact={onFact} /></td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The name of the company's GICS class, else of its NACE class. */
function industryOf(content: Partial<S["ActivitiesContent"]> | undefined): string | undefined {
  const titled = content?.classifications?.filter((c) => c.title) ?? [];
  return (titled.find((c) => c.scheme === "GICS") ?? titled.find((c) => c.scheme.startsWith("NACE")))?.title ?? undefined;
}

function StewardshipFacts({ companyId, href }: { companyId: string; href: string }) {
  const { room, dialogue, meetings } = useStewardship(companyId);
  const engaged = { isPending: room.isPending || dialogue.isPending, isError: room.isError || dialogue.isError };
  const activity = room.data && dialogue.data && lastActivity(engagementRows(room.data.engagements, dialogue.data));
  const agm = lastAgm(meetings.data ?? []);
  return (
    <Section title="Stewardship" link={["Open", href]}>
      <Facts rows={[
        ["Last engagement", answered(engaged, activity ? dateText(activity.date) : "none yet")],
        ["Last AGM", answered(meetings, agm ? dateText(agm.meeting_date) : "none yet")],
        [agm && sourceNote(agm) ? "Votes there" : "Our votes there", agm && voteSummary(agm) + sourceNote(agm)],
      ]} />
    </Section>
  );
}

function MainRisks({ company, ledgerHref }: { company: string; ledgerHref: string }) {
  const query = useRiskFactors(company);
  const risks = query.data?.risks ?? [];
  if (query.isError) return <Section title="Main risks"><p className="error-text">The risk factors could not be loaded.</p></Section>;
  if (!risks.length) return null;
  const counts = new Map<string, number>();
  for (const { theme } of risks) if (theme !== "other") counts.set(theme, (counts.get(theme) ?? 0) + 1);
  const largest = [...counts].sort((a, b) => b[1] - a[1]).slice(0, THEMES_SHOWN);
  return <Section title="Main risks" link={[`All ${risks.length}`, `${ledgerHref}?tab=profile`]}><Facts counts rows={largest.map(([theme, n]) => [themeText(theme), n])} /></Section>;
}

const THEME_NAME: Record<string, string> = { cyber: "Cyber security", geopolitical: "Geopolitics" };
/** `supply_chain` as `Supply chain`. */
const themeText = (theme: string) => THEME_NAME[theme] ?? theme.charAt(0).toUpperCase() + theme.slice(1).replace(/_/g, " ");

function HeldIn({ company }: { company: string }) {
  const holdings = useLedgerTab(company, "holdings").data?.content as Partial<S["HoldingsContent"]> | undefined;
  const holders = [...(holdings?.holders ?? [])].sort((a, b) => (b.weight_pct ?? 0) - (a.weight_pct ?? 0));
  const portfolios = useQuery({ ...portfoliosQuery, enabled: holders.length > 0 });
  if (!holders.length) return null;
  const nameOf = (id: string) => portfolios.data?.find((p) => p.portfolio_id === id)?.name ?? id;
  return <Section title="Held in"><Facts counts rows={holders.map((h) => [nameOf(h.holder_id), h.weight_pct != null && `${h.weight_pct.toFixed(2)}%`])} /></Section>;
}

/** The Overview tab (spec company-page, slice 1): the company on one page, key figures first. A stored figure opens its source in the panel. */
export function CompanyOverview({ head, onFiling }: { head: Head; onFiling?: () => void }) {
  const trends = useLedgerTab(head.id, "trends");
  const finances = useLedgerTab(head.id, "finances");
  const segments = useLedgerTab(head.id, "segments");
  const activities = useLedgerTab(head.id, "activities");
  const transition = useLedgerTab(head.id, "transition");
  const ratings = useCompanyRatings(head);
  const { selected, trailError, openFact, viewer } = useFactTrail();

  const error = [trends, finances, segments].find((q) => q.isError)?.error;
  if (error) return <p className="error-text" role="alert">{error.message}</p>;
  if (!trends.data || !finances.data || !segments.data) return <p className="muted" role="status">Loading…</p>;

  const page = `#/companies/${encodeURIComponent(head.id)}`;
  const ledgerHref = `${page}/ledger`;
  const financials = financialsOf(trends.data.content as Partial<S["TrendsContent"]>, finances.data.content as Partial<S["SeriesContent"]>);
  const rating = ratings.data?.[0];
  const planRating = ratings.data?.find((r) => /transition/i.test(r.name));
  const indicators = (transition.data?.content as Partial<S["TransitionContent"]> | undefined)?.rows?.length ?? 0;
  return (
    <div className="ov-page">
      <KeyFigures figures={[
        ...keyFigures(financials).map(({ text, factId, ...f }) => ({ ...f, value: text, onOpen: factId == null ? undefined : (el: HTMLElement) => openFact(factId, el) })),
        { label: "Rating", value: ratings.isPending ? "…" : rating?.letter ?? "", note: ratings.isPending ? undefined : ratings.isError ? "could not be loaded" : rating?.name ?? "not rated yet" },
      ]} />
      {trailError && selected == null && <p className="error-text" role="alert">{trailError}</p>}
      <div className="ov-columns">
        <div>
          <Section title="What the company does"><p className="muted">No description stored yet.</p></Section>
          <RevenueSources content={segments.data.content as Partial<S["SegmentsContent"]>} ledgerHref={ledgerHref} />
          <Section title="Financials" link={["In the ledger", `${ledgerHref}?tab=trends`]}>
            <FinancialsTable years={financials.years} currency={commonCurrency(financials)} lines={financialLines(financials)} onFact={openFact} />
          </Section>
        </div>
        <div>
          <Section title="At a glance">
            <Facts rows={[
              ["Industry", answered(activities, industryOf(activities.data?.content as Partial<S["ActivitiesContent"]> | undefined))], ["Sector", head.sector], ["Country", head.country],
              ["Employees", null], ["Ticker", head.ticker], ["ISIN", head.identifiers.find((i) => i.scheme === "ISIN")?.value],
              ["Latest report", head.latest_filing && <button type="button" className="link-button" onClick={onFiling}>{filingText(head.latest_filing)}</button>],
            ]} />
          </Section>
          <StewardshipFacts companyId={head.id} href={`${page}/stewardship`} />
          {indicators > 0 && (
            <Section title="Transition" link={["Open", `${page}/transition`]}>
              <Facts rows={[["Plan rating", answered(ratings, planRating?.letter)], ["Stored indicators", indicators]]} />
            </Section>
          )}
          <MainRisks company={head.id} ledgerHref={ledgerHref} />
          <HeldIn company={head.id} />
        </div>
      </div>
      {viewer}
    </div>
  );
}
