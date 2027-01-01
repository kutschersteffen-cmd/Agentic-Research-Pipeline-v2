import { OriginalLink } from "../../../../../components/OriginalPage";
import { LoadError } from "../../../../../components/LoadError";
import { dayMonth } from "../../../../../lib/issuer360";
import type { Project } from "../../../../../types";
import { Figure } from "../../ProjectOverview";
import { SearchList } from "../../SearchList";
import { SumLines, SumPages } from "./Calculation";
import { reportUrl, useBond, useImpact, useSums, type BondDetail, type Criterion, type ReportedFigure } from "./impactApi";
import { Assignment, BondChecks } from "./BondChecks";
import { GoalLines } from "./GoalLines";
import { TaxonomyUses } from "./TaxonomyUses";
import { StageFigures } from "./StageFigures";
import { listHref, type Chosen } from "./ListPicker";
import { amountText, CRITERION_STATUS, ENVIRONMENT, fieldName, LEVELS, MEASURES, millions, partName, SCOPES, shareText, STAGES, STATES } from "./words";

const isMoney = (f: ReportedFigure) => /^[A-Z]{3}$/.test(f.unit ?? "");
function valueText(f: ReportedFigure): string {
  if (f.field === "sdg_link") return `SDG ${f.value}`;
  if (f.value === null) return f.value_text ?? "–";
  if (isMoney(f)) return `${f.unit} ${millions(f.value)}`;
  return `${amountText(f.value)} ${f.unit === "pct" ? "%" : (f.unit ?? "")}`;
}
/** What the figure is about, beside its field. */
const about = (f: ReportedFigure) => [f.category && partName(f.category), f.region && partName(f.region), f.label].filter(Boolean).join(", ");

function Figures({ figures }: { figures: ReportedFigure[] }) {
  const measured = (f: ReportedFigure) => f.field in MEASURES;
  const sorted = [...figures].sort((a, b) => Number(measured(b)) - Number(measured(a)));
  return (
    <SearchList label="Reported figures" items={sorted} text={(f) => `${fieldName(f.field)} ${about(f)} ${f.quote}`}>
      {(shown) => (
        <table className="plain-table gbi-figures">
          <thead><tr><th scope="col">Figure</th><th scope="col" className="gbo-num">Value</th><th scope="col">In the report</th></tr></thead>
          <tbody>
            {shown.map((f) => (
              <tr key={f.ref}>
                <td>{fieldName(f.field)}<small className="muted gbo-under">{about(f)}</small></td>
                <td className="gbo-num"><span className="mono">{valueText(f)}</span>{measured(f) && <small className="muted gbo-under">{f.not_counted ? `Not counted: ${f.not_counted}` : `Counted, for ${f.reference_currency} ${millions(f.reference_amount!)}`}</small>}{f.stages && f.stages.length > 0 && <small className="muted gbo-under">{f.stages.map((s) => STAGES[s.stage].name).join(" and ")}</small>}{f.share_open ? <small className="muted gbo-under">The report does not say that this is the financed part</small> : f.financed_part && <small className="muted gbo-under">Financed part: {f.financed_part}</small>}{f.rule && <small className="muted gbo-under">Rule {f.rule.number}: {f.rule.source}</small>}{f.doubt && (f.not_counted ? <small className="muted gbo-under">{f.doubt}</small> : <small className="gbo-under" data-need>Look again: {f.doubt}</small>)}</td>
                <td>{f.document_url ? <OriginalLink title={f.document} src={reportUrl(f.document)} web={f.document_url} quote={f.quote} page={f.page}>Page {f.page}</OriginalLink> : `Page ${f.page}`}<small className="muted gbo-under">{f.quote ? `“${f.quote}”` : "Read from a picture on the page"}</small></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </SearchList>
  );
}

function Terms({ bond }: { bond: BondDetail }) {
  const newest = bond.held[0];
  const facts: [string, string | null | undefined][] = [
    ["Issuer", bond.issuer], ["Coupon", bond.coupon_pct === null ? null : `${bond.coupon_pct} %`], ["Matures", bond.maturity === "perpetual" || bond.maturity?.startsWith("9999") ? "No fixed date" : bond.maturity && dayMonth(bond.maturity)],
    ["Issue size", bond.issue_size === null ? null : `${bond.currency} ${millions(bond.issue_size)}`],
    ["Held of the issue", newest?.nominal && bond.issue_size ? shareText(newest.nominal / bond.issue_size) : null],
    ["Green label", bond.green_label ?? (bond.checks.some((c) => c.key === "label" && c.state === "fine") ? "Shown by a document of the issuer" : "Not confirmed")], ["Source of the terms", bond.source],
  ];
  return <dl className="aprj-facts">{facts.filter(([, v]) => v).map(([k, v]) => <div key={k} className="gbi-fact"><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

function Held({ held }: { held: BondDetail["held"] }) {
  return (
    <section aria-labelledby="gbi-held">
      <h2 id="gbi-held" className="aprj-sub">Held</h2>
      <table className="plain-table">
        <thead><tr><th scope="col">Holdings of</th><th scope="col">Portfolio</th><th scope="col" className="gbo-num">Nominal</th></tr></thead>
        <tbody>{held.map((h) => <tr key={`${h.portfolio_id} ${h.as_of_date}`}><td className="mono">{dayMonth(h.as_of_date)}</td><td>{h.portfolio}</td><td className="mono gbo-num">{h.nominal === null ? "–" : millions(h.nominal)}</td></tr>)}</tbody>
      </table>
    </section>
  );
}

function CriteriaTable({ title, note, criteria }: { title: string; note?: string; criteria: Criterion[] }) {
  return (
    <section aria-label={title}>
      <h3 className="aprj-sub">{title}</h3>
      <p className="muted">{criteria.filter((c) => c.status === "met").length} of {criteria.length} met{note && `. ${note}`}</p>
      <table className="plain-table gbi-criteria">
        <thead><tr><th scope="col">Criterion</th><th scope="col">Status</th><th scope="col">Who says it</th></tr></thead>
        <tbody>
          {criteria.map((c) => (
            <tr key={c.key}>
              <td>{c.name}</td>
              <td>{CRITERION_STATUS[c.status]}{c.note && <small className="muted gbo-under">{c.note}</small>}</td>
              <td>{c.said_by ? <CriterionSource criterion={c} /> : c.status === "met" || c.status === "partly" || c.status === "not_met" ? "ARP, from the figures in the report" : "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function CriterionSource({ criterion: c }: { criterion: Criterion }) {
  const page = `page ${c.page}`;
  return <>{c.said_by!.charAt(0).toUpperCase() + c.said_by!.slice(1)}, {c.document_url ? <OriginalLink title={c.document!} src={reportUrl(c.document!)} web={c.document_url} quote={c.quote} page={c.page}>{page}</OriginalLink> : page}<small className="muted gbo-under">“{c.quote}” {c.document}</small></>;
}

type UseInScope = NonNullable<BondDetail["criteria"]["uses"]>[number];
const Verdict = ({ verdict: v }: { verdict: UseInScope["icma"] }) => <td><span data-need={v.scope === "needs_person" || undefined}>{SCOPES[v.scope]}</span><small className="muted gbo-under">{v.reason}</small><small className="muted gbo-under">{v.source}</small></td>;

/** What the proceeds pay for, and whether the text of each standard names it. */
function Uses({ uses }: { uses: UseInScope[] }) {
  if (!uses.length) return null;
  return (
    <section aria-label="Uses of the proceeds">
      <h3 className="aprj-sub">Uses of the proceeds against the standards</h3>
      <p className="muted">ICMA’s list is open: “not named” is no exclusion.</p>
      <table className="plain-table gbi-criteria">
        <thead><tr><th scope="col">Use</th><th scope="col">ICMA</th><th scope="col">EU standard</th></tr></thead>
        <tbody>
          {uses.map((u) => (
            <tr key={`${u.name} ${u.icma.reason} ${u.eu.reason}`}>
              <td>{partName(u.name)}{u.share !== null && <small className="muted gbo-under">{shareText(u.share)} of the proceeds</small>}{u.goal && <small className="muted gbo-under">Goal: {ENVIRONMENT[u.goal]}. {u.goal_source}</small>}</td>
              <Verdict verdict={u.icma} />
              <Verdict verdict={u.eu} />
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** Which part of the proceeds pays running costs instead of assets, as far as the report says. */
function OperatingCosts({ stated }: { stated: BondDetail["criteria"]["operating_costs"] }) {
  const page = stated && `page ${stated.page}`;
  return (
    <section aria-label="Operating costs">
      <h3 className="aprj-sub">Operating costs (OpEx)</h3>
      <p>{!stated ? "Not stated" : stated.share === null ? "Among the uses, but the report does not say how much" : `${stated.share.toLocaleString("en", { maximumFractionDigits: 1 })} % of the allocated proceeds`}</p>
      {stated && <p className="muted">{stated.note && `${stated.note}. `}{stated.document}, {stated.document_url ? <OriginalLink title={stated.document!} src={reportUrl(stated.document!)} web={stated.document_url} quote={stated.quote} page={stated.page}>{page}</OriginalLink> : page}: “{stated.quote}”</p>}
      <p className="muted">Running costs work only in the year they are paid, assets for many years. ICMA allows supporting expenditure. The European standard allows only some costs, such as maintenance, research and renovation, from the three years before the issue.</p>
    </section>
  );
}

/** Which criteria of ICMA and the EU standard the bond meets as far as ARP can tell, with who says it and where. */
function Criteria({ profile }: { profile: BondDetail["criteria"] }) {
  const of = (standard: Criterion["standard"]) => profile.criteria.filter((c) => c.standard === standard);
  return (
    <section aria-labelledby="gbi-criteria">
      <h2 id="gbi-criteria" className="aprj-sub">Green bond criteria</h2>
      <CriteriaTable title="ICMA Green Bond Principles" criteria={of("icma")} />
      <CriteriaTable title="European Green Bond Standard" note={profile.european_label ? "The bond is a European Green Bond" : "Comparison only: the bond does not have the European label"} criteria={of("eu")} />
      <Uses uses={profile.uses ?? []} />
      <OperatingCosts stated={profile.operating_costs} />
    </section>
  );
}

/** One bond: its share of the reported figures on the chosen day, its terms, and every reported figure with page and quote. */
export function ImpactBond({ project, chosen, securityId }: { project: Project; chosen: Chosen; securityId: string }) {
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  const { data: bond, error } = useBond(securityId);
  const { data: impact } = useImpact(at.portfolio, at.day);
  const { data: sums } = useSums(at.portfolio, at.day);
  const sum = sums?.bonds.find((b) => b.security_id === securityId);
  const back = <a href={listHref(project, "results", at)}>← All bonds</a>;
  if (error) return <><p className="aprj-back">{back}</p><LoadError what="The bond" error={error} /></>;
  if (!bond) return <p className="muted loading" role="status">Loading…</p>;
  const row = impact?.bonds.find((b) => b.security_id === securityId);
  const avoided = row?.measures.ghg_avoided;
  const forGoals = (impact?.goal_figures ?? []).filter((f) => f.security_id === securityId);
  const stages = (impact?.stages ?? []).filter((s) => s.security_id === securityId);
  return (
    <>
      <div className="aprj-back">{back} <strong>{bond.name}</strong> <span className="mono muted">{bond.isin}</span></div>
      {row ? (
        <>
          <dl className="aprj-figures" aria-label="Key figures">
            <Figure label="Avoided CO₂, t a year" value={avoided ? amountText(avoided.amount) : "–"} />
            <Figure label="Nominal held" value={`${row.currency} ${millions(row.nominal)}`} />
            {row.main_goal && <Figure label="Main goal" value={ENVIRONMENT[row.main_goal]} />}
            <Figure label="Of portfolio" value={shareText(row.share_of_volume)} />
          </dl>
          <p>
            <span data-need={STATES[row.state].need}>{STATES[row.state].name}.</span> {row.level ? `Report covers: ${LEVELS[row.level].toLowerCase()}.` : `${STATES[row.state].what}.`}
            {sum && <><SumLines sum={sum} /><small className="gbo-under"><SumPages sum={sum} project={project} at={at} /></small></>}
          </p>
          {stages.length > 0 && <section aria-labelledby="gbi-stages"><h2 id="gbi-stages" className="aprj-sub">Has the avoided CO₂ happened?</h2><StageFigures lines={stages} /></section>}
          {forGoals.length > 0 && <section aria-labelledby="gbi-beside"><h2 id="gbi-beside" className="aprj-sub">Beside CO₂</h2><GoalLines figures={forGoals} open /></section>}
        </>
      ) : impact && <p>{chosen.portfolio.name} did not hold this bond on {dayMonth(chosen.day)}.</p>}
      <div className="gbi-two"><section aria-labelledby="gbi-terms"><h2 id="gbi-terms" className="aprj-sub">Terms</h2><Terms bond={bond} /></section><Held held={bond.held} /></div>
      <BondChecks checks={bond.checks} exclusions={bond.exclusions} />
      <Criteria profile={bond.criteria} />
      {bond.pools.filter((p) => p.taxonomy).slice(0, 1).map((p) => <TaxonomyUses key={p.pool_id} profile={p.taxonomy!} />)}
      {bond.pools.filter((p) => p.figures.length > 0).map((p) => (
        <section key={p.name} aria-label={p.name}>
          <h2 className="aprj-sub">{p.name}</h2>
          <p className="muted">{p.relation === "older_bond" ? "This report covers an older bond of the issuer, so nothing in it counts here." : `Covers: ${LEVELS[p.level].toLowerCase()}.${p.allocated_share < 1 ? ` ${shareText(p.allocated_share)} of the proceeds are allocated, so its figures count for that part.` : ""}`} {p.figures[0].document}</p>
          <Assignment securityId={securityId} pool={p} />
          <Figures figures={p.figures} />
        </section>
      ))}
    </>
  );
}
