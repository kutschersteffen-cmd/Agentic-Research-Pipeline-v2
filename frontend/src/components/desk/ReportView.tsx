import { useState } from "react";
import { FileFrame } from "../FileLink";
import { PdfPageView } from "../PdfPageView";

/** A company's report as something to open: its file, the page the answer stands on and the quote to mark. */
export interface OpenReport { company: string; filename: string; url: string; page: number | null; quote?: string }

/** The report itself in the page: the cited page with the quote marked, or page 1 when nothing was found. */
export function ReportView({ report }: { report: OpenReport }) {
  const [page, setPage] = useState(report.page ?? 1);
  const [zoom, setZoom] = useState(100);
  if (!report.filename.toLowerCase().endsWith(".pdf")) return <FileFrame className="desk-report-frame" url={report.url} title={report.filename} />;
  return <PdfPageView rawUrl={report.url} page={page} pages={null} onPage={setPage} zoom={zoom} onZoom={setZoom} mark={page === report.page ? report.quote : undefined} />;
}
