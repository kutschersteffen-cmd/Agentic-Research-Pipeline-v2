import { useEffect, useMemo, useState } from "react";
import { comparingOf } from "../../voting/benchmark";
import { useVotes } from "../../voting/useVotes";
import { useFigures } from "../figures/api";
import { FIRST_YEAR, type Shown } from "../figures/content";
import { useThemeNames } from "../standardsApi";
import { send } from "./api";
import type { Chart } from "./charts";
import type { Report } from "./reports";
import type { Change } from "./ReportSection";

const TYPING_MS = 500;
const NONE: Chart[] = [];
const untitled = (charts: Chart[]) => JSON.stringify(charts.map((c) => ({ ...c, widget: { ...c.widget, title: "" } })));

/** The charts of the report with the changes of this person, which are stored at once; a title when the person stops typing. */
export function useCharts(report: Report, { mutate, isPending }: Change) {
  const stored: Chart[] = report.code?.charts ?? NONE;
  const [mine, setMine] = useState<{ charts: Chart[]; typing: boolean } | null>(null);
  const charts = mine?.charts ?? stored;
  useEffect(() => {
    if (!mine || isPending || mine.charts.some((c) => !c.widget.title.trim())) return;
    const store = () => mutate(() => send.change(report, { charts: mine.charts }), { onSettled: () => setMine((now) => (now === mine ? null : now)) });
    const timer = window.setTimeout(store, mine.typing ? TYPING_MS : 0);
    return () => window.clearTimeout(timer);
  }, [mine, isPending, mutate, report]);
  return { charts, unsaved: mine !== null, change: (next: Chart[]) => setMine({ charts: next, typing: untitled(next) === untitled(charts) }) };
}
export type Charts = ReturnType<typeof useCharts>;

/** What the charts are drawn from. Only what one of them needs is loaded. */
export function useChartData(year: number, charts: Chart[]) {
  const needs = (source: Chart["source"]) => charts.some((c) => c.source === source);
  const { votes, names, error, retry } = useVotes(needs("votes"));
  const themes = useThemeNames();
  const desk = useFigures(needs("desk") ? [year, ...(year > FIRST_YEAR ? [year - 1] : [])] : []);
  const { figures } = desk;
  const shown = useMemo((): Shown | null => (figures?.length ? { years: [figures[0]], before: figures[1], counts: "engagements", themes } : null), [figures, themes]);
  const ofVotes = useMemo(() => (votes && names ? { votes, names, comparing: comparingOf(null, null, votes) } : null), [votes, names]);
  return {
    year, ofVotes, shown, error: error ?? desk.error, retry: () => { retry(); desk.refetch(); },
    ready: (!needs("votes") || ofVotes !== null) && (!needs("desk") || shown !== null),
  };
}
export type ChartData = ReturnType<typeof useChartData>;
