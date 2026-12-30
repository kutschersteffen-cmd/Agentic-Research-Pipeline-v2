import { useState } from "react";
import { CompanyCell } from "../../../components/ui/CompanyLogo";
import { ScreenHead } from "../../../components/ScreenHead";
import type { Company } from "./api";
import { number, type Risks } from "./model";
import { Drawing, Pick, Report, Seg, companyHref, go, tip } from "./parts";

const W = 1000, H = 560, EDGE = 14;

export function Companies({ risks }: { risks: Risks }) {
  const [view, setView] = useState<"map" | "table">("map");
  const [sector, setSector] = useState("");
  const [find, setFind] = useState("");
  const words = find.trim().toLowerCase();
  const shown = risks.companies.filter((c) => (!sector || c.sector === sector) && (!words || c.name.toLowerCase().includes(words)));
  return (
    <div className="tb-page">
      <ScreenHead title="By company" lead={`${number(risks.companies.length)} companies and what they name in their newest annual report.`} />
      <div className="cr-controls">
        <input type="search" className="cr-find" aria-label="Find a company" placeholder="Find a company" value={find} onChange={(e) => setFind(e.target.value)} />
        <Pick label="Sector" options={[["", "All"], ...risks.sectors.map((s): [string, string] => [s, s])]} value={sector} onChange={setSector} />
        <Seg label="Show" options={[["map", "Map"], ["table", "Table"]]} value={view} onChange={setView} />
      </div>
      {view === "map" ? <CompanyMap all={risks.companies} chosen={sector || words ? shown : null} /> : <CompanyTable shown={shown} />}
    </div>
  );
}

/** Every company a dot. The table shows the same companies, so the dots are for the pointer only. */
function CompanyMap({ all, chosen }: { all: Company[]; chosen: Company[] | null }) {
  const on = new Set(chosen);
  return (
    <>
      <Drawing width={W} height={H} min={640} label={`Map of ${all.length} companies. The table shows the same companies.`}>
        <g aria-hidden="true">{[...all].sort((a, b) => Number(on.has(a)) - Number(on.has(b))).map((c) => (
          <circle key={c.company_id} className={on.has(c) ? "cr-company on" : "cr-company"} cx={EDGE + c.at[0] * (W - 2 * EDGE)} cy={EDGE + c.at[1] * (H - 2 * EDGE)} r={on.has(c) ? 6 : 5} onClick={() => go(companyHref(c.company_id))} {...tip(c.name, c.sector, `${c.names.length} risks named`)} />
        ))}</g>
      </Drawing>
      <p className="muted">Close dots name similar risks; rare risks count more. The axes have no meaning of their own. {chosen ? `${chosen.length} companies are highlighted.` : "Choose a sector or search to highlight companies."} Click a dot to open the company.</p>
    </>
  );
}

const CompanyTable = ({ shown }: { shown: Company[] }) => (
  <div className="tb-table-wrap" data-long="true">
    <table className="tb-table" aria-label="Companies">
      <thead><tr><th>Company</th><th className="rs-wide">Sector</th><th className="tb-number">Risks named</th><th>Report</th></tr></thead>
      <tbody>{shown.map((c) => <tr key={c.company_id}><td><CompanyCell company={c.company_id} name={c.name}><a href={companyHref(c.company_id)}>{c.name}</a></CompanyCell></td><td className="rs-wide">{c.sector}</td><td className="tb-number">{c.names.length}</td><td><Report url={c.url}>SEC</Report></td></tr>)}</tbody>
    </table>
    {!shown.length && <p className="muted">No company found.</p>}
  </div>
);
