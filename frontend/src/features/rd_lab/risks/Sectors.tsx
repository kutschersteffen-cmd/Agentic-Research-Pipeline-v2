import { useState, type ReactNode } from "react";
import { ScreenHead } from "../../../components/ScreenHead";
import { OverYears } from "./OverYears";
import { percent, share, type Risks } from "./model";
import { Pick, Seg, riskHref, tip } from "./parts";

type View = "one" | "all" | "years";
type Order = "gap" | "most" | "area";
const LEAD: Record<View, string> = {
  one: "What sets a sector apart? Click a risk to see its companies.",
  all: "How many companies of a sector name a risk. Click a field to see them.",
  years: "What is new, what fades? The same companies in their last three annual reports.",
};

export function Sectors({ risks }: { risks: Risks }) {
  const [view, setView] = useState<View>("one");
  const views = <Seg label="Show" options={[["one", "One sector against all"], ["all", "All sectors"], ["years", "Over the years"]]} value={view} onChange={setView} />;
  return (
    <div className="tb-page">
      <ScreenHead title="By sector" lead={LEAD[view]} />
      {view === "one" ? <OneSector risks={risks} views={views} /> : view === "all" ? <AllSectors risks={risks} views={views} /> : <OverYears risks={risks} views={views} />}
    </div>
  );
}

const along = (share: number) => `${share * 100}%`;

/** Two dots per risk: the sector and all companies. */
function OneSector({ risks, views }: { risks: Risks; views: ReactNode }) {
  const [sector, setSector] = useState(risks.sectors[0] ?? "");
  const [order, setOrder] = useState<Order>("gap");
  const rows = risks.categories.map((c, i) => ({ c, all: share(risks, i), here: share(risks, i, sector) }));
  const by: Record<Order, (a: typeof rows[number], b: typeof rows[number]) => number> = {
    gap: (a, b) => b.here - b.all - (a.here - a.all), most: (a, b) => b.here - a.here,
    area: (a, b) => risks.areas.indexOf(a.c.area) - risks.areas.indexOf(b.c.area) || b.here - a.here,
  };
  return (
    <>
      <div className="cr-controls">
        {views}
        <Pick label="Sector" options={risks.sectors.map((s) => [s, `${s} (${risks.size.get(s)})`])} value={sector} onChange={setSector} />
        <Pick label="Order" options={[["gap", "More often than others"], ["most", "Most often named"], ["area", "Area"]]} value={order} onChange={(to) => setOrder(to as Order)} />
      </div>
      <p className="cr-key"><span><i />{sector}</span><span><i className="all" />All companies</span></p>
      <div className="cr-window cr-dots" tabIndex={0} role="region" aria-label={`${sector} compared with all companies`}>
        <div className="cr-axis" aria-hidden="true"><span /><span>{[0, 25, 50, 75, 100].map((v) => <i key={v} style={{ left: `${v}%` }}>{v}%</i>)}</span></div>
        {rows.sort(by[order]).map(({ c, all, here }) => (
          <a key={c.key} className="cr-dot-row" href={riskHref(c.key)} aria-label={`${c.name}: ${percent(here)} in this sector, ${percent(all)} of all`} {...tip(`${percent(here)} of ${sector}`, c.name, `${percent(all)} of all companies`)}>
            <span>{c.name}</span>
            <span className="cr-track"><u style={{ left: along(Math.min(all, here)), width: along(Math.abs(here - all)) }} /><i className="all" style={{ left: along(all) }} /><i style={{ left: along(here) }} /></span>
          </a>
        ))}
      </div>
    </>
  );
}

function AllSectors({ risks, views }: { risks: Risks; views: ReactNode }) {
  const [compared, setCompared] = useState<"share" | "gap">("share");
  const gap = compared === "gap";
  return (
    <>
      <div className="cr-controls">{views}<Seg label="Numbers" options={[["share", "Share of companies"], ["gap", "Compared with all"]]} value={compared} onChange={setCompared} /></div>
      <p className="muted">{gap ? "The gap to all companies, in points." : "In percent. A stronger colour means more companies."}</p>
      <div className="cr-window cr-heat" tabIndex={0} role="region" aria-label="Risks by sector">
        <table>
          <thead><tr><th>Risk</th>{risks.sectors.map((s) => <th key={s} scope="col">{s}</th>)}</tr></thead>
          <tbody>{risks.categories.map((c, i) => (
            <tr key={c.key}>
              <th scope="row"><a href={riskHref(c.key)}>{c.name}</a></th>
              {risks.sectors.map((s) => {
                const value = share(risks, i, s) - (gap ? share(risks, i) : 0), points = Math.round(value * 100);
                return (
                  <td key={s}><a href={`${riskHref(c.key)}?sector=${encodeURIComponent(s)}`} aria-label={`${c.name}, ${s}: ${points}`}
                    style={{ background: `color-mix(in srgb, var(${value < 0 ? "--arp-ink3" : "--cat-1"}) ${Math.round(Math.abs(value) * (gap ? 90 : 58))}%, transparent)` }}>{gap && points > 0 && "+"}{String(points).replace("-", "−")}</a></td>
                );
              })}
            </tr>
          ))}</tbody>
        </table>
      </div>
    </>
  );
}
