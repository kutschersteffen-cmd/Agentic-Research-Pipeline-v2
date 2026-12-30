import { useEffect, useState, type ReactNode } from "react";
import { FileStage } from "../../voting/FileStage";
import type { Sheet } from "../../voting/files";
import { InFileContext } from "../../voting/openDetails";
import { aboutOf, ChartBody, mayBeTable } from "./ReportCharts";
import { pictureOf, wordsIn, type Chart, type Picture } from "./charts";
import { useChartData } from "./useCharts";

/** Draws the charts of a report for a file or for the reader, beside the visible page, and hands over their pictures. */
export function useDrawn(year: number, charts: Chart[]) {
  const [wanted, setWanted] = useState<{ charts: Chart[]; then: (pictures: Picture[]) => void } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const end = (failed: string | null) => { setWanted(null); setError(failed); };
  const stage: ReactNode = wanted && <Stage year={year} charts={wanted.charts} onFailed={end} onDrawn={(sheets, stage) => { const words = Array.from(stage.children, wordsIn); end(null); wanted.then(wanted.charts.map((c, i) => pictureOf(c, sheets[i], words[i]))); }} />;
  return { stage, error, busy: wanted !== null, draw: (then: (pictures: Picture[]) => void) => { setError(null); if (charts.length) setWanted({ charts, then }); else then([]); } };
}
export type Drawn = ReturnType<typeof useDrawn>;

function Stage({ year, charts, onDrawn, onFailed }: { year: number; charts: Chart[]; onDrawn: (sheets: Sheet[], stage: HTMLElement) => void; onFailed: (message: string) => void }) {
  const data = useChartData(year, charts);
  const failed = data.error !== null;
  useEffect(() => { if (failed) onFailed("The data of a chart could not be loaded."); }, [failed]); // eslint-disable-line react-hooks/exhaustive-deps -- the stage is removed with it
  if (!data.ready || failed) return null;
  const shown = (chart: Chart, table: boolean) => <ChartBody chart={{ ...chart, widget: { ...chart.widget, table } } as Chart} data={data} />;
  return (
    <InFileContext.Provider value={true}>
      <FileStage format="pdf" palette="App" short onDrawn={onDrawn} onFailed={onFailed} parts={charts.map((c) => ({
        key: c.id, title: c.widget.title, about: aboutOf(c, data), wide: false, chart: mayBeTable(c) && !c.widget.table ? shown(c, false) : null, table: shown(c, true),
      }))} />
    </InFileContext.Provider>
  );
}
