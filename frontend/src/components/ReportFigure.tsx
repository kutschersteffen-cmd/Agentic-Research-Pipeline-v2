import { useId, useState } from "react";
import { paletteStyle } from "./charts/palettes";
import type { Figure } from "./charts/widget/figure";
import { ShowSwitch, type WidgetShow } from "./charts/widget/Widget";
import { WidgetChart } from "./charts/widget/WidgetChart";
import type { Report, ReportChart } from "../lib/report";
import "./reportFigure.css";

type Row = Record<string, unknown>;

const count = (v: number) => String(v);

const figureOf = (c: ReportChart): Figure => ({
  title: c.heading,
  rows: c.rows.map((r) => ({ key: String(r[0]), label: String(r[0]), values: c.plotted.map((i) => Number(r[i])) })),
  series: c.plotted.map((i, j) => ({ name: c.columns[i], color: j === 0 ? 5 : 0 })),
  format: count,
  ordered: true,
  compared: true,
  overTime: c.kind === "column",
});

/** One section of the answer as a chart, its figures as a table one click away. */
export function ReportFigure({ chart, language }: { chart: ReportChart; language: Report["language"] }) {
  const [show, setShow] = useState<WidgetShow>("chart");
  const heading = useId();
  const cells = (row: (string | number)[], both: string | number) => (chart.separate ? row : [row[0], both, ...row.slice(3)]); // "23 of 35" in one column
  return (
    <section className="rf" lang={language} aria-labelledby={heading} style={paletteStyle("App")}>
      <div className="rf-head">
        <h4 id={heading} className="ask-md-h">{chart.heading}</h4>
        <ShowSwitch show={show} onShow={setShow} />
      </div>
      {show === "chart" ? <WidgetChart type={chart.kind === "bar" ? "ranking" : "bar"} figure={figureOf(chart)} /> : (
        <div className="rf-scroll" tabIndex={0} role="group" aria-labelledby={heading}>
          <table className="rf-table rf-numbers">
            <thead><tr>{cells(chart.columns, chart.columns[1]).map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>{chart.rows.map((r) => <tr key={String(r[0])}>{cells(r, `${r[1]} ${WORDS[language].of} ${r[2]}`).map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const WORDS = {
  en: { of: "of", naming: "Votes naming this reason", all: "Votes in this answer", columns: ["Date", "Company", "Proposal", "Vote"], for: "For", against: "Against", abstain: "Abstain", withhold: "Withhold" },
  de: { of: "von", naming: "Stimmen mit diesem Grund", all: "Stimmen dieser Antwort", columns: ["Datum", "Unternehmen", "Vorschlag", "Stimme"], for: "Dafür", against: "Dagegen", abstain: "Enthaltung", withhold: "Stimme verweigert" },
};

/** The votes behind the charts, company by company, in a window of fixed height; `naming`: only those that name the reason asked for. */
export function ReportVotes({ report, rows, total, naming }: { report: Report; rows: Row[]; total: number; naming: boolean }) {
  const words = WORDS[report.language];
  const text = (v: unknown) => (v === null || v === undefined ? "—" : String(v));
  const said = (v: unknown) => (v === "for" || v === "against" || v === "abstain" || v === "withhold" ? words[v] : text(v));
  const sorted = [...rows].sort((a, b) => `${text(a.issuer_name)} ${text(a.meeting_date)}`.localeCompare(`${text(b.issuer_name)} ${text(b.meeting_date)}`));
  const title = `${naming ? words.naming : words.all} (${total > rows.length ? `${rows.length} ${words.of} ${total}` : rows.length})`;
  return (
    <section className="rf" lang={report.language}>
      <h4 className="ask-md-h">{title}</h4>
      <div className="rf-scroll" tabIndex={0} role="group" aria-label={title}>
        <table className="rf-table">
          <thead><tr>{words.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {sorted.map((r, i) => (
              <tr key={i}><td>{text(r.meeting_date).slice(0, 10)}</td><td>{text(r.issuer_name)}</td><td>{text(r.description)}</td><td>{said(r.vote)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
