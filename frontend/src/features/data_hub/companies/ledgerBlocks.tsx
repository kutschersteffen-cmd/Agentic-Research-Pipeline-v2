import type { ReactNode } from "react";
import { countryName } from "../../../lib/country";
import type { CompanyRating, S } from "../../../types";
import { CompanyDocuments } from "./CompanyDocuments";
import { ControversialActivities } from "./ControversialActivities";
import { FinancialsTable } from "./FinancialsTable";
import { CompanyFacts, EngagementAndVotes, Portfolios, ProvidersAndRuns, Ratings, Relations, RiskFactors, Section, ThemesAndDrivers, TransitionValues } from "./LedgerSections";
import type { OpenFact } from "./Marks";
import { RevenueBars } from "./RevenueBars";
import { financialsOf, newest, shareOf } from "./companyFinancials";
import type { useHolders } from "./companyQueries";
import { dateText, lastActivity, lastAgm, type EngagementRow, type Meeting } from "./companyStewardship";
import { hasEvidence, notInvolved, type ActivityVerdict, type Overview } from "./involvement";
import { industryOf, orderedAxes, pctText, risksByTheme, segmentName, valueText, weightText } from "./ledgerFormat";
import { GAP } from "../../../lib/gap";

/** One topic of the ledger. `body` is null when nothing is stored for it. */
export type Block = { id: string; title: string; summary?: string; count?: string; body: ReactNode | null };

/** Everything stored about a company, as its ledger reads it. */
export type LedgerData = {
  head: S["LedgerHead"]; profile: Pick<S["ProfileContent"], "description" | "employees">;
  activities: S["ActivitiesContent"]; trends: S["TrendsContent"]; finances: S["SeriesContent"]; segments: S["SegmentsContent"];
  relations: S["RelationsContent"]; transition: S["TransitionContent"]; sources: S["SourcesContent"];
  risks: S["RiskFactorOut"][]; groups: S["PortfolioGroup"][]; engagements: EngagementRow[]; meetings: Meeting[];
  holders: ReturnType<typeof useHolders>["holders"]; ratings: CompanyRating[]; files: number;
  involvement: Overview | undefined;
  failed: Set<string>; // the ids of the blocks whose data could not be loaded
};

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
const line = (parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(GAP);

function company({ head, profile, activities, groups }: LedgerData, onFact: OpenFact): Block {
  const isin = head.identifiers.find((i) => i.scheme === "ISIN")?.value;
  return {
    id: "company", title: "Company", summary: line([industryOf(activities), countryName(head.country), isin && `ISIN ${isin}`]),
    body: <CompanyFacts head={head} profile={profile} onFact={onFact} classifications={activities.classifications} groups={groups} />,
  };
}

function financials({ trends, finances }: LedgerData, onFact: OpenFact): Block {
  const f = financialsOf(trends, finances);
  const revenue = newest(f, "revenue");
  const margin = revenue && shareOf(f.series.operating_income?.[revenue.at], revenue.row);
  return {
    id: "financials", title: "Financials", count: plural(f.years.length, "year"),
    summary: revenue ? `Revenue ${valueText(revenue.row.value, revenue.row.unit)}${margin != null ? `, operating margin ${pctText(margin)}` : ""}` : undefined,
    body: f.years.length ? <FinancialsTable financials={f} onFact={onFact} /> : null,
  };
}

function segments({ segments: { axes: stored } }: LedgerData): Block {
  const axes = orderedAxes(stored);
  const largest = axes[0]?.items[0];
  return {
    id: "segments", title: "Segments and regions", count: plural(axes.length, "breakdown"),
    summary: largest && `Largest: ${segmentName(largest.name, axes[0].axis)}${largest.share_pct != null ? ` ${pctText(largest.share_pct)}` : ""}`,
    body: axes.length ? <RevenueBars axes={axes} /> : null,
  };
}

function involvement({ head, involvement: o }: LedgerData, onOpen: (a: ActivityVerdict) => void, open: string | null): Block {
  return {
    id: "involvement", title: "Controversial activities", count: o && hasEvidence(o) ? `FY${o.year}` : undefined,
    summary: o && (hasEvidence(o) ? `Not involved in ${notInvolved(o)} of ${o.activities.length} activities` : "No evidence yet"),
    body: o ? <ControversialActivities companyId={head.id} company={head.name} overview={o} open={open} onOpen={onOpen} /> : null,
  };
}

function risks({ risks: all }: LedgerData): Block {
  const groups = risksByTheme(all);
  const largest = risksByTheme(all.filter((r) => r.theme !== "other")).slice(0, 3);
  return {
    id: "risks", title: "Risk factors", count: plural(all.length, "risk"), summary: line(largest.map(([theme, list]) => `${theme} ${list.length}`)),
    body: all.length ? <RiskFactors groups={groups} /> : null,
  };
}

function transition({ head, transition: { rows } }: LedgerData, onFact: OpenFact): Block {
  const newestYear = Math.max(...rows.map((r) => r.fy ?? 0));
  return {
    id: "transition", title: "Transition values", count: plural(rows.length, "value"), summary: newestYear > 0 ? `Newest from FY${newestYear}` : undefined,
    body: rows.length ? <><p><a href={pageHref(head, "transition")}>Assessment on the Transition page</a></p><TransitionValues rows={rows} onFact={onFact} /></> : null,
  };
}

function themes({ activities: c }: LedgerData): Block {
  const names = [...c.tracked_themes.map((t) => t.name), ...new Set(c.exposures.map((e) => e.taxonomy_id))];
  const drivers = c.drivers.length;
  const runs = c.themes.length;
  return {
    id: "themes", title: "Themes and drivers", count: names.length ? plural(names.length, "theme") : undefined,
    summary: line([...names.slice(0, 3), drivers > 0 && plural(drivers, "driver"), names.length === 0 && runs > 0 && plural(runs, "theme run")]),
    body: names.length + drivers + runs > 0 ? <ThemesAndDrivers c={c} /> : null,
  };
}

function stewardship({ head, engagements, meetings }: LedgerData): Block {
  const activity = lastActivity(engagements);
  const agm = lastAgm(meetings);
  return {
    id: "stewardship", title: "Engagement and votes", count: plural(meetings.length, "meeting"),
    summary: line([activity && `Last engagement ${dateText(activity.date)}`, agm && `Last AGM ${dateText(agm.meeting_date)}`]),
    body: engagements.length + meetings.length > 0 ? <EngagementAndVotes engagements={engagements} meetings={meetings} href={pageHref(head, "stewardship")} /> : null,
  };
}

function relations({ relations: c }: LedgerData): Block {
  const rows = [...c.out, ...c.in];
  return {
    id: "relations", title: "Group and supply chain", count: plural(rows.length, "relation"), summary: line(rows.slice(0, 3).map((r) => r.company.name)),
    body: rows.length ? <Relations c={c} /> : null,
  };
}

function portfolios({ holders }: LedgerData): Block {
  return {
    id: "portfolios", title: "Portfolios", count: plural(holders.length, "portfolio"), summary: line(holders.slice(0, 3).map((h) => `${h.name} ${weightText(h.weight_pct)}`)),
    body: holders.length ? <Portfolios holders={holders} /> : null,
  };
}

function ratings({ ratings: all }: LedgerData): Block {
  return { id: "ratings", title: "Ratings", count: plural(all.length, "rating"), summary: all[0] && `${all[0].name} ${all[0].letter}`, body: all.length ? <Ratings ratings={all} /> : null };
}

function documents({ head, sources: c, files }: LedgerData): Block {
  const docs = c.documents;
  const newestDoc = [...docs].sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""))[0];
  const sourceCount = Math.max(docs.length, files) + c.provider_loads.length + c.runs.length;
  return {
    id: "documents", title: "Documents and sources", count: plural(sourceCount, "source"), summary: newestDoc?.title,
    body: sourceCount === 0 ? null : (
      <>
        {docs.length + files > 0 && <Section title="Documents"><CompanyDocuments companyId={head.id} docs={docs} /></Section>}
        <ProvidersAndRuns c={c} />
      </>
    ),
  };
}

const pageHref = (head: S["LedgerHead"], tab: string) => `#/companies/${encodeURIComponent(head.id)}/${tab}`;

/** The ledger's blocks in the order they are shown (spec company-page, "Ledger blocks"). */
export const ledgerBlocks = (data: LedgerData, onFact: OpenFact, onActivity: (a: ActivityVerdict) => void, activity: string | null = null): Block[] => [
  company(data, onFact), financials(data, onFact), segments(data), involvement(data, onActivity, activity), risks(data), transition(data, onFact), themes(data),
  stewardship(data), relations(data), portfolios(data), ratings(data), documents(data),
];
