import { useState, type ReactNode } from "react";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import { countryName } from "../../../lib/country";
import type { S } from "../../../types";
import { FinancialsTable } from "./FinancialsTable";
import { RevenueBars } from "./RevenueBars";
import { financialsOf, hasMore, keyFigures } from "./companyFinancials";
import type { OpenSource } from "./CompanyPage";
import type { GapId } from "./ExtractMissing";
import { GapState } from "./GapState";
import { useAnnualReport, useCompanyRatings, useGaps, useHolders, useLedgerTab, useRiskFactors, useStewardship, useStoredFilings } from "./companyQueries";
import { SECTION_NAMES, firstParagraph, reportText, sourceText, wordsText } from "./secFilings";
import { dateText, engagementRows, lastActivity, lastAgm, sourceNote, voteSummary } from "./companyStewardship";
import type { OpenFact } from "./Marks";
import { filingText, industryOf, risksByTheme, valueText, weightText } from "./ledgerFormat";
import { dayText } from "../release/format";
import { HoldingsLine, sharedDate } from "./HoldingsLine";
import { ReleasedFromArgus } from "./ReleasedFromArgus";
import { useFactTrail } from "./useFactTrail";
import { apiMessage } from "../../../lib/apiError";
import "./companyOverview.css";

type Head = S["LedgerHead"];

const OVERVIEW_AXES = ["segment", "operating_segment", "geography", "product_company"];
const LINES_PER_AXIS = 8;
const THEMES_SHOWN = 5;
const FILINGS_SHOWN = 5;

function Section({ title, link, card, children }: { title: string; link?: [text: string, href: string]; card?: boolean; children: ReactNode }) {
  return (
    <section className="wb-section" data-box={card ? "card" : undefined}>
      <div className="wb-title"><h2>{title}</h2>{link && <a href={link[1]}>{link[0]}</a>}</div>
      {children}
    </section>
  );
}

/** What a call that may still run, or that failed, says in place of its value: neither reads as "there is none". */
const answered = (query: { isPending: boolean; isError: boolean }, value: ReactNode): ReactNode =>
  query.isPending ? "…" : query.isError ? <span className="error-text">could not be loaded</span> : value;

const Facts = ({ rows, counts }: { rows: [label: ReactNode, value: ReactNode][]; counts?: boolean }) => (
  <dl className={counts ? "ov-facts ov-counts" : "ov-facts"}>{rows.map(([label, value], i) => <div key={i}><dt>{label}</dt><dd>{value || "—"}</dd></div>)}</dl>
);

type OnExtract = (gap: GapId) => void;

/** An empty block: what it lacks, and how it could be filled from the annual report. */
function Missing({ companyId, id, empty, onExtract }: { companyId: string; id: GapId; empty: string; onExtract?: OnExtract }) {
  const gap = useGaps(companyId).data?.gaps.find((g) => g.id === id);
  if (gap && gap.state !== "missing") return <GapState gap={gap} />;
  return (
    <>
      <p className="muted">{empty}{gap && onExtract && <> <button type="button" className="link-button" onClick={() => onExtract(id)}>Extract from the annual report</button></>}</p>
      {gap && <GapState gap={gap} />}
    </>
  );
}

type Profile = ReturnType<typeof useLedgerTab>;
const profileOf = (profile: Profile) => profile.data?.content as Partial<S["ProfileContent"]> | undefined;

/** The report's own words where no description is stored; `empty` when there is no report either. */
function FromReport({ head, href, empty }: { head: Head; href: string; empty: ReactNode }) {
  const { data, isLoading, isError } = useAnnualReport(head, "business");
  const text = firstParagraph(data?.sections.find((s) => s.name === "business" && s.status === "found")?.text ?? "");
  if (isLoading) return <p className="muted loading" role="status">Loading…</p>;
  if (isError) return <p className="error-text">The description could not be loaded.</p>;
  if (!text) return empty;
  return <><p className="own-words">{text}</p><p className="muted">First paragraph of “Business”, {sourceText(data!.filing!)}. <a href={`${href}?section=business`}>Read in the annual report</a></p></>;
}

function LatestFilings({ head, href }: { head: Head; href: string }) {
  const { data, isError } = useStoredFilings(head);
  if (isError) return <Section card title="Latest filings"><p className="error-text">The filings could not be loaded.</p></Section>;
  if (!data?.filings.length) return null;
  return <Section card title="Latest filings" link={[`All ${data.filings.length}`, `${href}?view=list`]}><Facts counts rows={data.filings.slice(0, FILINGS_SHOWN).map((f) => [reportText(f), dayText(f.filed_at)])} /></Section>;
}

function ReportSections({ head, href }: { head: Head; href: string }) {
  const { data } = useAnnualReport(head, "business");
  const sections = data?.sections.filter((s) => s.status !== "not_found") ?? [];
  if (!sections.length) return null;
  return <Section card title="Annual report"><Facts counts rows={sections.map((s) => [<a key={s.name} href={`${href}?section=${s.name}`}>{SECTION_NAMES[s.name]}</a>, wordsText(s.characters)])} /></Section>;
}

function Description({ head, filingsHref, profile, onFact, onExtract }: { head: Head; filingsHref: string; profile: Profile; onFact: OpenFact; onExtract?: OnExtract }) {
  const row = profileOf(profile)?.description;
  return (
    <Section title="What the company does">
      {profile.isPending ? <p className="muted loading" role="status">Loading…</p> : profile.isError ? <p className="error-text">The description could not be loaded.</p> : row ? <><p>{String(row.value)}</p><p className="muted">Source: <button type="button" className="link-button" onClick={(e) => onFact(row.fact_id, e.currentTarget)}>{row.source_label.replace(/ p\.(\d+)$/, ", p. $1")}</button></p></>
        : <FromReport head={head} href={filingsHref} empty={<Missing companyId={head.id} id="profile" empty="No description stored yet." onExtract={onExtract} />} />}
    </Section>
  );
}

function RevenueSources({ companyId, content, ledgerHref, onExtract }: { companyId: string; content: Partial<S["SegmentsContent"]> | undefined; ledgerHref: string; onExtract?: OnExtract }) {
  const axes = OVERVIEW_AXES.flatMap((id) => content?.axes?.filter((a) => a.axis === id) ?? []);
  return (
    <Section title="Where the revenue comes from" link={axes.length ? ["All breakdowns", `${ledgerHref}?open=segments`] : undefined}>
      {axes.length === 0 ? <Missing companyId={companyId} id="segments" empty="Not stored yet." onExtract={onExtract} /> : <RevenueBars axes={axes} limit={LINES_PER_AXIS} />}
    </Section>
  );
}

function StewardshipFacts({ companyId, href }: { companyId: string; href: string }) {
  const { room, dialogue, meetings } = useStewardship(companyId);
  const engaged = { isPending: room.isPending || dialogue.isPending, isError: room.isError || dialogue.isError };
  const activity = room.data && dialogue.data && lastActivity(engagementRows(room.data.engagements, dialogue.data));
  const agm = lastAgm(meetings.data ?? []);
  return (
    <Section card title="Stewardship" link={["Open", href]}>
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
  if (query.isError) return <Section card title="Main risks"><p className="error-text">The risk factors could not be loaded.</p></Section>;
  if (!risks.length) return null;
  const largest = risksByTheme(risks.filter((r) => r.theme !== "other")).slice(0, THEMES_SHOWN);
  return <Section card title="Main risks" link={[`All ${risks.length}`, `${ledgerHref}?open=risks`]}><Facts counts rows={largest.map(([theme, list]) => [theme, list.length])} /></Section>;
}

function HeldIn({ company }: { company: string }) {
  const { holders, error } = useHolders(company);
  if (error) return <Section card title="Held in"><p className="error-text">The portfolios could not be loaded.</p></Section>;
  if (!holders.length) return null;
  const oneDate = sharedDate(holders) !== null;
  return (
    <Section card title="Held in">
      <HoldingsLine holders={holders} />
      <Facts counts rows={holders.map((h) => [h.name, oneDate || !h.as_of_date ? weightText(h.weight_pct) : `${weightText(h.weight_pct)}, ${dayText(h.as_of_date)}`])} />
    </Section>
  );
}

/** The Overview tab (spec company-page, slice 1): the company on one page, key figures first. A stored figure opens its source in the panel. */
export function CompanyOverview({ head, onFiling, onExtract, openSource }: { head: Head; onFiling?: () => void; onExtract?: OnExtract; openSource: OpenSource }) {
  const profile = useLedgerTab(head.id, "profile");
  const trends = useLedgerTab(head.id, "trends");
  const finances = useLedgerTab(head.id, "finances");
  const statements = useLedgerTab(head.id, "statements").data?.content as S["SeriesContent"] | undefined;
  const [showAll, setShowAll] = useState(false);
  const segments = useLedgerTab(head.id, "segments");
  const activities = useLedgerTab(head.id, "activities");
  const transition = useLedgerTab(head.id, "transition");
  const ratings = useCompanyRatings(head);
  const { selected, trailError, openFact, viewer } = useFactTrail();

  const error = [trends, finances, segments].find((q) => q.isError)?.error;
  if (error) return <p className="error-text" role="alert">{apiMessage(error)}</p>;
  if (!trends.data || !finances.data || !segments.data) return <p className="muted loading" role="status">Loading…</p>;

  const page = `#/companies/${encodeURIComponent(head.id)}`;
  const ledgerHref = `${page}/ledger`;
  const filingsHref = `${page}/filings`;
  const financials = financialsOf(trends.data.content as Partial<S["TrendsContent"]>, finances.data.content as Partial<S["SeriesContent"]>);
  const allFigures = keyFigures(financials);
  const figures = allFigures.some((f) => f.text && f.text !== "—") ? allFigures : []; // five dashes say nothing; the Financials below say what is missing
  const employees = profileOf(profile)?.employees;
  const rating = ratings.data?.[0];
  const planRating = ratings.data?.find((r) => /transition/i.test(r.name));
  const indicators = (transition.data?.content as Partial<S["TransitionContent"]> | undefined)?.rows?.length ?? 0;
  return (
    <div className="ov-page">
      <KeyFigures figures={[
        ...figures.map(({ text, factId, ...f }) => ({ ...f, value: text, onOpen: factId == null ? undefined : (el: HTMLElement) => openFact(factId, el) })),
        { label: "Rating", value: ratings.isPending ? "…" : rating?.letter ?? "", note: ratings.isPending ? undefined : ratings.isError ? "could not be loaded" : rating?.name ?? "not rated yet" },
      ]} />
      {trailError && selected == null && <p className="error-text" role="alert">{trailError}</p>}
      <div className="ov-columns">
        <div>
          <Description head={head} filingsHref={filingsHref} profile={profile} onFact={openFact} onExtract={onExtract} />
          <RevenueSources companyId={head.id} onExtract={onExtract} content={segments.data.content as Partial<S["SegmentsContent"]>} ledgerHref={ledgerHref} />
          <Section title="Financials" link={["In the ledger", `${ledgerHref}?open=financials`]}>
            <FinancialsTable financials={financials} all={showAll ? statements : undefined} onFact={openFact} />
            {statements && hasMore(statements) && <p><button type="button" className="link-button" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>{showAll ? "Show main figures" : "Show all 26 figures"}</button></p>}
          </Section>
          <ReleasedFromArgus company={head.id} name={head.name} openSource={openSource} />
        </div>
        <div className="ov-side">
          <Section card title="At a glance">
            <Facts rows={[
              ["Industry", answered(activities, industryOf(activities.data?.content as Partial<S["ActivitiesContent"]> | undefined))], ["Sector", head.sector], ["Country", countryName(head.country)],
              ["Employees", answered(profile, employees && <button type="button" className="link-button" onClick={(e) => openFact(employees.fact_id, e.currentTarget)}>{valueText(employees.value, null)}</button>)], ["Ticker", head.ticker], ["ISIN", head.identifiers.find((i) => i.scheme === "ISIN")?.value],
              ["Latest report", head.latest_filing && <button type="button" className="link-button" onClick={onFiling}>{filingText(head.latest_filing)}</button>],
            ]} />
          </Section>
          <StewardshipFacts companyId={head.id} href={`${page}/stewardship`} />
          {transition.isError && <Section card title="Transition"><p className="error-text">The transition values could not be loaded.</p></Section>}
          {indicators > 0 && (
            <Section card title="Transition" link={["Open", `${page}/transition`]}>
              <Facts rows={[["Plan rating", answered(ratings, planRating?.letter)], ["Stored indicators", indicators]]} />
            </Section>
          )}
          <LatestFilings head={head} href={filingsHref} />
          <ReportSections head={head} href={filingsHref} />
          <MainRisks company={head.id} ledgerHref={ledgerHref} />
          <HeldIn company={head.id} />
        </div>
      </div>
      {viewer}
    </div>
  );
}
