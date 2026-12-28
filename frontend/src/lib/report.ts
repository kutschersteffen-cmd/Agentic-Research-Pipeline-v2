/** The charts of a written answer (`result.report`, built in `backend/arp/agent/vote_answer.py`), in the language of the question. */

export type ReportChart = { heading: string; kind: "bar" | "column"; columns: string[]; rows: (string | number)[][]; plotted: number[] };
export type Report = { language: "de" | "en"; charts: ReportChart[] };

export function reportOf(result: unknown): Report | null {
  const report = (result as { report?: Report } | null | undefined)?.report;
  return report && Array.isArray(report.charts) ? report : null;
}
