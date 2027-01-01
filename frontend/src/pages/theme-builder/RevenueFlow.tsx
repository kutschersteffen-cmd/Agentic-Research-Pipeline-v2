import { useState, type ReactNode } from "react";
import { saveBlob } from "../../api/client";
import { paletteStyle } from "../../components/charts/palettes";
import { Flow, flowOrder, outcomeName, type FlowBusiness } from "../../components/charts/widget/Flow";
import { ShowSwitch, type WidgetShow } from "../../components/charts/widget/Widget";
import { toCsv } from "../../lib/board";
import { harmless } from "../../features/data_hub/portfolios/exportFile";
import type { CompanyReading } from "./themeApi";

/** The businesses as the flow draws them; none when the reading has no amounts (all of the businesses have one, or none). */
function flowBusinesses(businesses: CompanyReading["businesses"]): FlowBusiness[] | null {
  const list = businesses.flatMap((b) => (b.amount == null ? [] : [{ name: b.name, revenue: b.revenue, amount: b.amount, outcome: b.matches }]));
  return list.length >= 2 && list.length === businesses.length ? list : null;
}

/** The file of the flow: one row per business, in the order of the flow. */
function save(company: string, list: FlowBusiness[]) {
  const rows = flowOrder(list).map((b) => [harmless(b.name), harmless(b.revenue), b.amount, outcomeName(b.outcome)]);
  const name = company.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "");
  saveBlob(new Blob([toCsv(["Business", "Revenue", "Amount", "Counts"], rows)], { type: "text/csv;charset=utf-8" }), `${name}-revenue.csv`);
}

/** Under the calculation: the flow of the company's revenue to what counts, or `table` (the list of today) when it has no amounts. */
export function RevenueFlow({ company, businesses, table }: { company: string; businesses: CompanyReading["businesses"]; table: ReactNode }) {
  const [show, setShow] = useState<WidgetShow>("chart");
  const list = flowBusinesses(businesses);
  if (!list) return table;
  return (
    <>
      <div className="tb-flow-bar">
        <ShowSwitch show={show} onShow={setShow} />
        <span className="wg-group"><button type="button" className="wg-button" onClick={() => save(company, list)}>Export</button></span>
      </div>
      {show === "chart" ? <div style={paletteStyle("App")}><Flow company={company} businesses={list} /></div> : table}
    </>
  );
}
