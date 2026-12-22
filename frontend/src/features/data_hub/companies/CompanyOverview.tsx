import type { ReactNode } from "react";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { countryName } from "../../../lib/country";
import type { S } from "../../../types";
import { FinancialsTable } from "./FinancialsTable";
import { RevenueBars } from "./RevenueBars";
import { financialsOf, keyFigures } from "./companyFinancials";
import { useCompanyRatings, useHolders, useLedgerTab, useRiskFactors, useStewardship } from "./companyQueries";
import { dateText, engagementRows, lastActivity, lastAgm, sourceNote, voteSummary } from "./companyStewardship";
import { filingText, industryOf, risksByTheme, weightText } from "./ledgerFormat";
import { useFactTrail } from "./useFactTrail";
import "./companyOverview.css";

type Head = S["LedgerHead"];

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
    <Section title="Where the revenue comes from" link={axes.length ? ["All breakdowns", `${ledgerHref}?open=segments`] : undefined}>
      {axes.length === 0 ? <p className="muted">Not stored yet.</p> : <RevenueBars axes={axes} fy={content?.fy} limit={LINES_PER_AXIS} />}
    </Section>
  );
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
  const largest = risksByTheme(risks.filter((r) => r.theme !== "other")).slice(0, THEMES_SHOWN);
  return <Section title="Main risks" link={[`All ${risks.length}`, `${ledgerHref}?open=risks`]}><Facts counts rows={largest.map(([theme, list]) => [theme, list.length])} /></Section>;
}

function HeldIn({ company }: { company: string }) {
  const { holders, error } = useHolders(company);
  if (error) return <Section title="Held in"><p className="error-text">The portfolios could not be loaded.</p></Section>;
  if (!holders.length) return null;
  return <Section title="Held in"><Facts counts rows={holders.map((h) => [h.name, weightText(h.weight_pct)])} /></Section>;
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
          <Section title="Financials" link={["In the ledger", `${ledgerHref}?open=financials`]}>
            <FinancialsTable financials={financials} onFact={openFact} />
          </Section>
        </div>
        <div>
          <Section title="At a glance">
            <Facts rows={[
              ["Industry", answered(activities, industryOf(activities.data?.content as Partial<S["ActivitiesContent"]> | undefined))], ["Sector", head.sector], ["Country", countryName(head.country)],
              ["Employees", null], ["Ticker", head.ticker], ["ISIN", head.identifiers.find((i) => i.scheme === "ISIN")?.value],
              ["Latest report", head.latest_filing && <button type="button" className="link-button" onClick={onFiling}>{filingText(head.latest_filing)}</button>],
            ]} />
          </Section>
          <StewardshipFacts companyId={head.id} href={`${page}/stewardship`} />
          {transition.isError && <Section title="Transition"><p className="error-text">The transition values could not be loaded.</p></Section>}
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
