import type { ReactNode } from "react";
import { CompanyCell } from "../../../components/ui/CompanyLogo";
import { ThemeEvidenceList } from "../../../components/ThemeEvidenceList";
import { roleText } from "../../../lib/themeTracking";
import type { CompanyRating, S } from "../../../types";
import { graphUrl } from "../../../lib/themeGraphView";
import { driverHash, throughText } from "../../../lib/drivers";
import { HoldingsLine } from "./HoldingsLine";
import { Marks, type OpenFact } from "./Marks";
import type { useHolders } from "./companyQueries";
import type { LedgerData } from "./ledgerBlocks";
import { dateText, isUpcoming, meetingName, sourceNote, voteSummary, type EngagementRow, type Meeting } from "./companyStewardship";
import { exposureShareText, ledgerHref, pctText, relationText, sourceCountText, storedText, valueText, weightText, type risksByTheme } from "./ledgerFormat";
import { GAP } from "../../../lib/gap";

type Row = S["ValueRow"];

/** A value; with a fact behind it, a button that opens the fact trail. */
function Value({ row, onFact }: { row: Row; onFact: OpenFact }) {
  return (
    <>
      <button type="button" className="link-button mono" title={storedText(row.value, row.unit)} onClick={(e) => onFact(row.fact_id, e.currentTarget)}>{valueText(row.value, row.unit)}</button>
      <Marks marks={row.marks} />
    </>
  );
}

function Table({ caption, head, className, children }: { caption: string; head: string[]; className?: string; children: ReactNode }) {
  return (
    <div className={className ? `table-wrap ${className}` : "table-wrap"} role="region" aria-label={caption} tabIndex={0}>
      <table className="data-table">
        <caption className="visually-hidden">{caption}</caption>
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="ledger-section"><h3>{title}</h3>{children}</section>
);

/** The tracked themes (spec theme-tracking, slice 4) whose texts name this company, with the texts behind each. */
function TrackedThemes({ themes }: { themes: S["TrackedThemeLine"][] }) {
  return (
    <Section title="Tracked themes">
      <ul className="ledger-list">
        {themes.map((t) => (
          <li key={t.candidate_id}>
            <strong>{t.name}</strong>{" "}
            <span className="muted">{t.flag}{GAP}{roleText(t.role, t.in_company_search)}{GAP}{t.mention_count} {t.mention_count === 1 ? "text" : "texts"}{GAP}{t.period}</span>
            <ThemeEvidenceList evidence={t.evidence} />
          </li>
        ))}
      </ul>
    </Section>
  );
}

/** The company's verdicts on theme graph nodes in its newest run per taxonomy (spec ontology-context, slice 4). */
function ThemeExposures({ rows }: { rows: S["ExposureRow"][] }) {
  return (
    <Section title="Theme exposures">
      <Table className="ledger-exposures" caption="Theme exposures" head={["Theme", "Activity", "Verdict", "Share", "Basis", "Evidence", "Run"]}>
        {rows.map((r) => (
          <tr key={`${r.run_id}:${r.node_id}`}>
            <td>{r.taxonomy_id} v{r.taxonomy_version}</td>
            <td><a href={graphUrl(r.taxonomy_id, r.taxonomy_version)}>{r.node_name}</a></td>
            <td>{r.verdict}</td>
            <td className="mono">{exposureShareText(r)}</td>
            <td>{r.basis ?? "—"}</td>
            <td>{sourceCountText(r.evidence_count)}</td>
            <td><a className="mono" href={`#/rdLab/run/${encodeURIComponent(r.run_id)}`}>{r.run_id}</a></td>
          </tr>
        ))}
      </Table>
    </Section>
  );
}

/** The drivers that reach this company, one row per hit (spec theme-drivers, slice 3). */
function Drivers({ drivers }: { drivers: S["CompanyDriver"][] }) {
  return (
    <Section title="Drivers">
      <Table caption="Drivers" className="ledger-exposures" head={["Driver", "Kind", "Through", "Direction", "Mechanism", "Band", "Share"]}>
        {drivers.flatMap((d) => d.hits.map((h, i) => (
          <tr key={`${d.driver_id}:${i}`}>
            <td><a href={driverHash(d.driver_id)}>{d.title}</a></td>
            <td>{d.kind}</td>
            <td>{throughText(h)}</td>
            <td>{h.direction}</td>
            <td>{h.mechanism}</td>
            <td>{h.band}</td>
            <td className="mono">{exposureShareText(h)}</td>
          </tr>
        )))}
      </Table>
    </Section>
  );
}

/** The company's identifiers, classifications, parent and the saved groups it is in. */
export function CompanyFacts({ head, profile, classifications, groups, onFact }: { head: S["LedgerHead"]; profile: LedgerData["profile"]; onFact: OpenFact; classifications: S["ClassificationRow"][]; groups: S["PortfolioGroup"][] }) {
  const identifiers = head.identifiers.filter((i) => i.scheme !== "USER" && i.scheme !== "UNIVERSE"); // the user's own list id and a saved universe's internal one
  const said = [profile.description, profile.employees].filter((row) => row != null);
  return (
    <>
      {said.length > 0 && (
        <Table caption="Company profile" className="ledger-profile" head={["Fact", "Year", "Value"]}>
          {said.map((r) => <tr key={r.fact_id}><td>{r.label}</td><td className="mono">{r.fy ?? "—"}</td><td><Value row={r} onFact={onFact} /></td></tr>)}
        </Table>
      )}
      {head.parent && <p>Part of <a href={ledgerHref(head.parent.id)}>{head.parent.name}</a></p>}
      {identifiers.length > 0 && (
        <Section title="Identifiers">
          <Table caption="Identifiers" head={["Scheme", "Value"]}>{identifiers.map((i) => <tr key={`${i.scheme}:${i.value}`}><td>{i.scheme}</td><td className="mono">{i.value}</td></tr>)}</Table>
        </Section>
      )}
      {classifications.length > 0 && (
        <Section title="Classifications">
          <Table caption="Classifications" head={["Scheme", "Code", "Name", "Share", "Basis", "Source"]}>
            {classifications.map((x) => (
              <tr key={`${x.scheme}:${x.code}`}>
                <td>{x.scheme}</td>
                <td className="mono">{x.code}<Marks marks={x.marks} /></td>
                <td>{x.title ?? "—"}</td>
                <td className="mono">{x.share_pct != null ? pctText(x.share_pct) : "—"}</td>
                <td>{x.basis}</td>
                <td className="muted">{x.source}</td>
              </tr>
            ))}
          </Table>
        </Section>
      )}
      {groups.length > 0 && (
        <Section title="Groups">
          <ul className="ledger-list">{groups.map((g) => <li key={g.group_id}>{g.name}</li>)}</ul>
        </Section>
      )}
    </>
  );
}

export function ThemesAndDrivers({ c }: { c: S["ActivitiesContent"] }) {
  return (
    <>
      {c.exposures.length > 0 && <ThemeExposures rows={c.exposures} />}
      {c.drivers.length > 0 && <Drivers drivers={c.drivers} />}
      {c.themes.length > 0 && (
        <Section title="Theme runs">
          <ul className="ledger-list">
            {c.themes.map((t) => <li key={t.run_id}><a href={`#/rdLab/run/${encodeURIComponent(t.run_id)}`}>{t.run_id}</a> <span className="muted mono">{dateText(t.created_at)}</span></li>)}
          </ul>
        </Section>
      )}
      {c.tracked_themes.length > 0 && <TrackedThemes themes={c.tracked_themes} />}
    </>
  );
}

export function Relations({ c }: { c: S["RelationsContent"] }) {
  const sides = ([["out", "Outgoing", c.out], ["in", "Incoming", c.in]] as const).filter(([, , rows]) => rows.length > 0);
  return (
    <>
      {sides.map(([dir, title, rows]) => (
        <Section key={dir} title={title}>
          <Table caption={title} head={["Relation", "Company", "Share", "Source", "Evidence"]}>
            {rows.map((r) => (
              <tr key={`${r.kind}:${r.company.id}:${r.effective_date}`}>
                <td>{relationText(r.kind, dir)}</td>
                <td><CompanyCell company={r.company.id} name={r.company.name}><a href={ledgerHref(r.company.id)}>{r.company.name}</a></CompanyCell></td>
                <td className="mono">{r.share_pct != null ? `${r.share_pct}%` : "—"}</td>
                <td className="muted">{r.source}</td>
                <td>{r.quote ? <q>{r.quote}</q> : "—"}{!r.grounded && <small className="ledger-mark">not verified</small>}</td>
              </tr>
            ))}
          </Table>
        </Section>
      ))}
    </>
  );
}

export function TransitionValues({ rows, onFact }: { rows: Row[]; onFact: OpenFact }) {
  return (
    <Table className="ledger-transition" caption="Transition values" head={["Indicator", "Period", "Value"]}>
      {rows.map((r) => (
        <tr key={r.fact_id}>
          <td>{r.label}</td>
          <td className="mono">{r.fy ?? "—"}</td>
          <td><Value row={r} onFact={onFact} /></td>
        </tr>
      ))}
    </Table>
  );
}

export function RiskFactors({ groups }: { groups: ReturnType<typeof risksByTheme<S["RiskFactorOut"]>> }) {
  return <div className="scroll-box scroll-groups" role="region" aria-label="Risk factors" tabIndex={0}>{groups.map(([theme, risks]) => (
    <Section key={theme} title={`${theme}, ${risks.length}`}>
      <ul className="ledger-list">{risks.map((r) => <li key={r.risk_id}>{r.heading}</li>)}</ul>
    </Section>
  ))}</div>;
}

export function EngagementAndVotes({ engagements, meetings, href }: { engagements: EngagementRow[]; meetings: Meeting[]; href: string }) {
  return (
    <>
      <p><a href={href}>Details on the Stewardship page</a></p>
      {engagements.length > 0 && (
        <Section title="Engagements">
          <Table caption="Engagements" head={["Engagement", "Status", "Last activity"]}>
            {engagements.map((e) => <tr key={e.engagement_id}><td>{e.theme ?? "—"}</td><td>{e.status ?? "—"}</td><td className="mono">{dateText(e.activities[0]?.date)}</td></tr>)}
          </Table>
        </Section>
      )}
      {meetings.length > 0 && (
        <Section title="Shareholder meetings">
          <Table caption="Shareholder meetings" head={["Meeting", "Date", "Our votes"]}>
            {meetings.map((m) => <tr key={m.meeting_id}><td>{meetingName(m) + sourceNote(m)}</td><td className="mono">{dateText(m.meeting_date)}</td><td>{isUpcoming(m) ? "upcoming" : voteSummary(m)}</td></tr>)}
          </Table>
        </Section>
      )}
    </>
  );
}

export function Portfolios({ holders }: { holders: ReturnType<typeof useHolders>["holders"] }) {
  return (
    <>
      <HoldingsLine holders={holders} />
      <Table caption="Portfolios" head={["Portfolio", "Weight", "As of"]}>
        {holders.map((h) => <tr key={`${h.kind}:${h.holder_id}`}><td>{h.name}</td><td className="mono">{weightText(h.weight_pct)}</td><td className="mono">{dateText(h.as_of_date)}</td></tr>)}
      </Table>
    </>
  );
}

export function Ratings({ ratings }: { ratings: CompanyRating[] }) {
  return (
    <Table caption="Ratings" head={["Rating", "Letter", "Version"]}>
      {ratings.map((r) => <tr key={r.rating_id}><td>{r.name}</td><td>{r.letter}{r.provisional && <Marks marks={["provisional"]} />}</td><td className="mono">{r.version}</td></tr>)}
    </Table>
  );
}

/** What the values come from beside documents: data providers and extraction runs. */
export function ProvidersAndRuns({ c }: { c: S["SourcesContent"] }) {
  return (
    <>
      {c.provider_loads.length > 0 && (
        <Section title="Provider data">
          <ul className="ledger-list">{c.provider_loads.map((p) => <li key={p.source_label}>{p.source_label} <span className="muted mono">as of {dateText(p.as_of)}</span></li>)}</ul>
        </Section>
      )}
      {c.runs.length > 0 && (
        <Section title="Runs">
          <Table caption="Runs" head={["Run", "Type", "Status", "Created"]}>
            {c.runs.map((r) => <tr key={r.run_id}><td className="mono">{r.run_id}</td><td>{r.run_type}</td><td>{r.status}</td><td className="mono">{dateText(r.created_at)}</td></tr>)}
          </Table>
        </Section>
      )}
    </>
  );
}
