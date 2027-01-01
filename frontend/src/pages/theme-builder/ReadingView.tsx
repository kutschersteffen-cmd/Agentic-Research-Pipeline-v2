import { useState, type ReactNode } from "react";
import { Failure, Loading } from "./parts";
import { SourceQuote } from "./RatingEvidence";
import { EXPOSURE, shareText } from "./RatingCells";
import { RevenueFlow } from "./RevenueFlow";
import type { CompanyRating, CompanyReading } from "./themeApi";

type Item = CompanyReading["risks"][number];

/** The exposure bands of the spec (20 % and 50 %), the same as the backend settings for the bands; says across how many levels the readings of a share run. */
const LEVEL_EDGES = [20, 50];
const levelOf = (share: number) => LEVEL_EDGES.filter((edge) => share >= edge).length;

/** Why the readings of a company could not settle its exposure. */
export function whyUnclear({ share_low: low, share_high: high }: Pick<CompanyRating, "share_low" | "share_high">) {
  if (low == null || high == null) return "The report states no share for this theme.";
  if (high === 0) return "The readings found no revenue for this theme.";
  const [from, to] = [low, high].map((x) => Math.round(x * 10) / 10);
  return `The readings of the share run from ${from} to ${to} %, across ${levelOf(high) - levelOf(low) === 2 ? "three" : "two"} levels.`;
}

const MANAGEMENT = { not_mentioned: "Not mentioned in the report", not_proven: "Not proven: the two readings disagree or the quote was not found" } as const;

function ItemView({ item }: { item: Item }) {
  return (
    <section className="tb-item">
      <h3>{item.title}</h3>
      <p>{item.text}</p>
      <SourceQuote source={item.source} />
      <h4>What the company does about it</h4>
      {item.management_state === "stated"
        ? <><p>{item.management}</p>{item.management_source && <SourceQuote source={item.management_source} />}</>
        : <p className="muted">{MANAGEMENT[item.management_state]}</p>}
    </section>
  );
}

/** The risks or the opportunities of a reading, and how many items were left out for want of proof. */
function Items({ items, leftOut }: { items: Item[]; leftOut: number }) {
  return (
    <>
      {items.length ? items.map((item, i) => <ItemView key={i} item={item} />) : <p className="muted">The report names none for this theme.</p>}
      {leftOut > 0 && <p className="muted">{leftOut} {leftOut === 1 ? "item" : "items"} left out: no proof in the report.</p>}
    </>
  );
}

type View = "exposure" | "risks" | "opportunities";

/** The panel of a company that has a reading: Exposure, Risks and Opportunities; `exposure` is what the panel showed before, below the share. */
export function ReadingPanel({ row, reading, error, exposure }: { row: CompanyRating; reading: CompanyReading | null | undefined; error: unknown; exposure: ReactNode }) {
  const [view, setView] = useState<View>("exposure");
  const views: [View, string][] = [["exposure", "Exposure"], ["risks", `Risks ${row.risks}`], ["opportunities", `Opportunities ${row.opportunities}`]];
  return (
    <>
      <div className="seg" role="group" aria-label="What to show">
        {views.map(([id, label]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{label}</button>)}
      </div>
      <Failure of={error} />
      {!reading && !error && <Loading />}
      {reading && view === "risks" && <Items items={reading.risks} leftOut={reading.risks_left_out} />}
      {reading && view === "opportunities" && <Items items={reading.opportunities} leftOut={reading.opportunities_left_out} />}
      {reading && view === "exposure" && <ExposureView row={row} reading={reading}>{exposure}</ExposureView>}
    </>
  );
}

const COUNTS = { fully: "Counts", partly: "Counts partly", no: "Does not count" } as const;

/** The level and the share, why an unclear one was unclear, the sum, the businesses behind it, then what the panel showed before. */
function ExposureView({ row, reading, children }: { row: CompanyRating; reading: CompanyReading; children: ReactNode }) {
  const was = row.rating === "Unclear" || row.correction?.before === "Unclear";
  const share = shareText(row);
  return (
    <>
      <h3>{EXPOSURE[row.rating]}, {share === "Not stated" ? "share not stated" : `${share} of revenue`}</h3>
      {row.correction && <p>Corrected by {row.correction.by}: from {EXPOSURE[row.correction.before]} to {EXPOSURE[row.rating]}. Reason: “{row.correction.reason}”</p>}
      {was && <><p>{whyUnclear(reading)}</p><p className="muted">{reading.share_note}</p></>}
      <h3>The calculation</h3>
      <p>{reading.calculation}</p>
      <RevenueFlow company={row.name} businesses={reading.businesses} table={(
        <ul className="tb-biz">
          {reading.businesses.map((b, i) => <li key={i}><span>{b.name}</span><span>{b.revenue}</span><small>{COUNTS[b.matches]}</small></li>)}
        </ul>
      )} />
      {reading.fossil_power_pct != null && <>
        <p><strong>Power from coal and gas:</strong> {Math.round(reading.fossil_power_pct * 10) / 10} % of generation</p>
        {reading.fossil_power_source && <SourceQuote source={reading.fossil_power_source} />}
      </>}
      {children}
    </>
  );
}
