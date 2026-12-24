import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { API_BASE } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { useListSearch } from "../../../lib/useListSearch";
import { refusalOf, useStep } from "../release/api";
import { percent } from "../release/format";
import { acceptPoint, companiesWithoutEsgQuery, loadQuery, type Accept, type Point } from "./api";
import { loadHref, sourceOf, wayOf, wizardHref } from "./hubText";
import { Jumps } from "./Jumps";
import { Icon } from "../../../components/Icon";

/** What happens while a point stays open. */
const MEANING: Record<Point["kind"], string> = {
  missing_holdings: "Portfolios would show this portfolio with an older date than the others, so sums over all portfolios would mix two dates.",
  unmatched: "The value of these securities counts, but no company page shows them.",
  sum_off: "Shares of this portfolio are worked out from weights that do not add up. The release can go on.",
  listed_twice: "Holdings, votes and engagements of one company may be split over two entries. The release can go on.",
  no_esg: "These companies stay empty in Portfolios. ARP does not estimate values. The release can go on.",
  esg_jump: "A factor of ten is mostly a wrong unit. ARP never changes a value by itself. The release can go on.",
};
const ACCEPTABLE: Point["kind"][] = ["missing_holdings", "sum_off", "no_esg"];

/** An open point in the right panel: what it means and what can be done. */
export function PointPanel({ point, asOf, mayPrepare, onClose }: { point: Point; asOf: string | null | undefined; mayPrepare: boolean; onClose: () => void }) {
  const [accepting, setAccepting] = useState(false);
  const way = wayOf(point, asOf);
  return (
    <SidePanel title={point.title} tab="Point" onClose={onClose}>
      <div className="dh-panel">
        {point.detail && <p>{point.detail}</p>}
        {point.weight_pct != null && <p>{percent(point.weight_pct)} of the value held.</p>}
        {point.kind === "no_esg" ? <CompaniesWithoutEsg /> : point.kind === "esg_jump" ? <JumpsOf loadId={sourceOf(point)} mayPrepare={mayPrepare} /> : <Facts point={point} />}
        <section><h3>What it means</h3><p>{MEANING[point.kind]}</p></section>
        {mayPrepare && (accepting ? <AcceptForm point={point} onCancel={() => setAccepting(false)} /> : (
          <span className="wg-actions">
            {way && <a className="button-link btn-primary" href={way.href}>{way.label}</a>}
            {point.kind === "sum_off" && <a className="button-link secondary" href={fileAgain(point)}>Load the file again</a>}
            {point.kind === "no_esg" && <a className="button-link secondary" href={wizardHref("esg")}>Load ESG data</a>}
            {ACCEPTABLE.includes(point.kind) && <button type="button" className="wg-button" onClick={() => setAccepting(true)}><Icon name="Approve" />Accept with a reason</button>}
          </span>
        ))}
      </div>
    </SidePanel>
  );
}

function fileAgain(point: Point): string {
  const source = sourceOf(point);
  return point.feed === "index" ? wizardHref("index", source.replace(/^index:/, "")) : wizardHref("holdings", source);
}

const MOST_FACTS = 20;
function Facts({ point }: { point: Point }) {
  if (point.facts.length === 0) return null;
  return (
    <>
      <dl className="lib-facts dh-facts">{point.facts.map((f, i) => <div key={i}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>
      {point.facts.length === MOST_FACTS && <p className="muted">The first {MOST_FACTS} are shown.</p>}
    </>
  );
}

function CompaniesWithoutEsg() {
  const { data, error } = useQuery(companiesWithoutEsgQuery);
  const { shown, search } = useListSearch(data ?? [], (c) => `${c.name} ${c.portfolios.join(" ")}`, "Search companies");
  if (error) return <p className="error-text" role="alert">{refusalOf(error)}</p>;
  if (!data) return <p className="muted loading" role="status">Loading the companies…</p>;
  return (
    <section>
      <div className="dr-head"><h3>Companies</h3><FileLink url={`${API_BASE}/api/data-hub/points/no_esg/companies.csv`} name="companies-without-esg.csv">Export</FileLink></div>
      {search}
      <ul className="scroll-box dh-companies" aria-label="Companies without ESG data">
        {shown.map((c) => (
          <li key={c.company_id ?? c.name}>
            {c.company_id ? <a href={`#/companies/${encodeURIComponent(c.company_id)}`}>{c.name}</a> : <span>{c.name}</span>}
            <span>{percent(c.weight_pct)}</span>
            <small>{c.portfolios.join(", ")}{c.simulated ? ". Simulated values only" : ""}</small>
          </li>
        ))}
      </ul>
      <p className="muted">The weight is the largest one in a portfolio.</p>
    </section>
  );
}

function JumpsOf({ loadId, mayPrepare }: { loadId: string; mayPrepare: boolean }) {
  const { data, error } = useQuery(loadQuery(loadId));
  if (error) return <p className="error-text" role="alert">{refusalOf(error)}</p>;
  if (!data) return <p className="muted loading" role="status">Loading the values…</p>;
  return <><Jumps load={data} mayDecide={mayPrepare} /><p><a href={loadHref(data)}>Open the load</a></p></>;
}

const HIGHEST_LIMIT = 0.5;
/** How far a sum is off, as its fact `Difference` says it (`-0.21 points`); null for another point. */
const offBy = (point: Point) => { const n = Math.abs(parseFloat(point.facts.find((f) => f.label === "Difference")?.value ?? "")); return Number.isNaN(n) ? null : n; };

function AcceptForm({ point, onCancel }: { point: Point; onCancel: () => void }) {
  const [reason, setReason] = useState("");
  const [valid, setValid] = useState<Accept["valid"]>("state");
  const off = point.kind === "sum_off" ? offBy(point) : null;
  const [limit, setLimit] = useState(() => (off === null ? "" : String(Math.min(HIGHEST_LIMIT, Math.ceil(off * 10) / 10))));
  const accept = useStep(() => acceptPoint({ point_ids: [point.point_id], reason: reason.trim(), valid, limit_pct: valid === "standing" && off !== null ? Number(limit) : null }));
  const standing = point.kind === "no_esg" ? "Until the next ESG file" : off !== null && off <= HIGHEST_LIMIT ? "Every state, up to a difference" : null;
  return (
    <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); accept.mutate(); }}>
      <label className="wg-field">Reason<textarea rows={3} required autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      {standing && (
        <fieldset className="seg co-scope dh-valid">
          <legend>Valid for</legend>
          <label><input type="radio" name="dh-valid" checked={valid === "state"} onChange={() => setValid("state")} />This state</label>
          <label><input type="radio" name="dh-valid" checked={valid === "standing"} onChange={() => setValid("standing")} />{standing}</label>
        </fieldset>
      )}
      {valid === "standing" && off !== null && (
        <label className="wg-field">Largest difference in points<input type="number" required min={off} max={HIGHEST_LIMIT} step="any" value={limit} onChange={(e) => setLimit(e.target.value)} /></label>
      )}
      <p className="muted">The person who releases the state sees your reason.</p>
      <span className="wg-actions">
        <button type="submit" className="btn-primary" disabled={!reason.trim() || accept.isPending} aria-busy={accept.isPending}><Icon name="Approve" />Accept</button>
        <button type="button" className="wg-button" onClick={onCancel}>Cancel</button>
      </span>
      {accept.isError && <p className="error-text" role="alert">{refusalOf(accept.error)}</p>}
    </form>
  );
}
