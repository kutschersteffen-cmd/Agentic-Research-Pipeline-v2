import type { ReactNode } from "react";
import { useQueries } from "@tanstack/react-query";
import { KeyFigures } from "../../../components/workbench/KeyFigures";
import type { S } from "../../../types";
import { alertsOfPortfolio, type AlertRow } from "./alerts";
import { AlertTable } from "./AlertTable";
import { SideBySide } from "./Compared";
import { FigureTable, type Column } from "./FigureTable";
import { formatCount, formatIntensity } from "./format";
import { engagementQuery } from "./queries";
import type { useAlerts } from "./useAlerts";
import { Icon } from "../../../components/Icon";

type Portfolio = S["PortfolioPositions"];
type Gap = S["ProgrammeGap"] & { key: string };

const GAPS: Column<Gap>[] = [
  { label: "Assessed", figure: true, text: (g) => formatCount(g.assessed_issuers) },
  { label: "Flagged", figure: true, text: (g) => formatCount(g.flagged_issuers) },
  { label: "Average gap", figure: true, text: (g) => formatIntensity(g.avg_gap_score) },
];

/** How much of the portfolio is engaged, its alerts, and what its companies lack in each engagement programme. */
export function EngagementView({ portfolios, alerts, onOpen, note }: {
  /** One, or the two that are compared. */
  portfolios: Portfolio[];
  alerts: ReturnType<typeof useAlerts>;
  onOpen: (alert: string) => void;
  /** Shown under the figures once they are there. */
  note: ReactNode;
}) {
  const reads = useQueries({ queries: portfolios.map((p) => engagementQuery(p.portfolio_id)) });
  if (alerts.loading || reads.some((r) => r.isPending)) return <p className="muted loading" role="status">Loading the engagement figures…</p>;
  if (alerts.failed || reads.some((r) => r.isError)) {
    return (
      <>
        <p className="error-text" role="alert">The engagement figures could not be loaded.</p>
        <button type="button" onClick={() => { alerts.retry(); reads.forEach((r) => void r.refetch()); }}><Icon name="Refresh" />Try again</button>
      </>
    );
  }
  const compared = portfolios.length > 1;
  const own = portfolios.map((p) => alertsOfPortfolio(alerts.rows, alerts.rules, p.portfolio_id, p.positions));
  const figures = [
    { label: "Engaged exposure", values: reads.map((r) => `${formatIntensity(r.data!.kpis.engaged_exposure_pct)}%`) },
    { label: "Alerts", values: own.map((rows) => formatCount(rows.length)) },
    { label: "Open", values: own.map((rows) => formatCount(rows.filter((row) => row.alert.status === "open").length)) },
  ];
  return (
    <>
      {compared ? <SideBySide figures={figures} /> : <KeyFigures figures={figures.map(({ label, values }) => ({ label, value: values[0] }))} />}
      <section className="wg pf-below" aria-label="Alerts">
        <header className="wg-head"><div><h2>{compared ? "Alerts of both portfolios" : "Alerts of this portfolio"}</h2></div></header>
        <AlertTable rows={eitherOf(own)} onOpen={onOpen} />
      </section>
      {portfolios.map((p, i) => <ProgrammeGaps key={p.portfolio_id} title={compared ? `Programme gaps of ${p.name}` : "Programme gaps"} gaps={reads[i].data!.programme_gaps} />)}
      {note}
    </>
  );
}

const eitherOf = (own: AlertRow[][]) => [...new Map(own.flat().map((row) => [row.key, row])).values()];

function ProgrammeGaps({ title, gaps }: { title: string; gaps: S["ProgrammeGap"][] }) {
  return (
    <section className="wg pf-below" aria-label={title}>
      <header className="wg-head"><div><h2>{title}</h2></div></header>
      <FigureTable name="Programme" rows={gaps.map((gap) => ({ ...gap, key: gap.programme_id }))} columns={GAPS} />
      {gaps.every((gap) => !gap.assessed_issuers) && <p className="wg-note">No company of this portfolio has been assessed yet.</p>}
    </section>
  );
}
