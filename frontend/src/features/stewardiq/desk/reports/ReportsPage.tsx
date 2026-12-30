import "./reports.css";
import { Frame, Waiting } from "../DeskPage";
import { ReportTabs } from "../ReportTabs";
import { useReport, useReports } from "./api";
import { NewReport } from "./NewReport";
import { ReportList } from "./ReportList";
import { ReportPage } from "./ReportPage";

function Listed() {
  const reports = useReports();
  return reports.data ? <ReportList reports={reports.data} /> : <Waiting query={reports} />;
}

function One({ id }: { id: string }) {
  const report = useReport(id);
  return report.data ? <ReportPage key={report.data.id} report={report.data} /> : <Waiting query={report} />;
}

/** `#/stewardiq/reports/reports[/new|/<id>]` (spec engagement-desk, slice 8). */
export function ReportsPage({ id }: { id?: string }) {
  return (
    <Frame title="Reports">
      <ReportTabs current="reports" />
      {id === "new" ? <NewReport /> : id ? <One key={id} id={id} /> : <Listed />}
    </Frame>
  );
}
