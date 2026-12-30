import { useMutation } from "@tanstack/react-query";
import { lightTokens } from "../../../../components/charts/elementPng";
import { Icon } from "../../../../components/Icon";
import { detailOf } from "../../../../lib/board";
import { Switch } from "../../voting/Switch";
import { downloadSlides, useReportSlides, type Audience, type Slide } from "./api";
import type { Chart, Picture } from "./charts";
import { ShownCharts } from "./ReportCharts";
import type { Report } from "./reports";
import type { ChartData } from "./useCharts";
import { useDrawn } from "./useDrawn";

const AUDIENCES: Record<Audience, string> = { board: "Governing body", clients: "Clients" };
type Props = { report: Report; audience: Audience; onAudience: (audience: Audience) => void; charts: Chart[]; data: ChartData; kept?: Picture[] | null; mayDownload: boolean };

/** The report as slides, as the PowerPoint has them. Nothing is typed here: they follow the report. */
export function Slides({ report, audience, onAudience, charts, data, kept, mayDownload }: Props) {
  const found = useReportSlides(report, audience);
  const slides = found.data ?? [];
  const shown = charts.filter((c) => slides.some((s) => s.charts.includes(c.id)));
  const drawn = useDrawn(report.year, shown);
  const file = useMutation({ mutationFn: (pictures: Picture[]) => downloadSlides(report, audience, pictures) });
  const busy = drawn.busy || file.isPending;
  const error = drawn.error ?? (file.isError ? detailOf(file.error) : null);
  return (
    <div className="uk-slides">
      <div className="uk-slides-head">
        <Switch label="Slides for" options={AUDIENCES} value={audience} onChange={onAudience} />
        {mayDownload && <button type="button" className="wg-button" disabled={busy || !slides.length} aria-busy={busy} onClick={() => (report.state === "draft" ? drawn.draw(file.mutate) : file.mutate([]))}><Icon name="Download" />PowerPoint</button>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {drawn.stage}
      {found.isError ? <p className="error-text" role="alert">The slides could not be loaded. <button type="button" className="link-button" onClick={() => void found.refetch()}>Try again</button></p>
        : !found.data && <p className="wg-note loading" role="status">Loading the slides…</p>}
      <ol style={{ ...lightTokens(), colorScheme: "light" }}>
        {slides.map((s, i) => <OneSlide key={`${audience}${i}`} slide={s} number={i + 1} draft={!report.code?.signature} charts={shown.filter((c) => s.charts.includes(c.id))} data={data} kept={kept} />)}
      </ol>
    </div>
  );
}

function OneSlide({ slide, number, draft, ...shown }: { slide: Slide; number: number; draft: boolean; charts: Chart[]; data: ChartData; kept?: Picture[] | null }) {
  return (
    <li className={number === 1 ? "uk-slide uk-cover" : "uk-slide"}>
      <h3>{slide.title}</h3>
      <div>
        {slide.lines.length > 1 ? <ul>{slide.lines.map((line) => <li key={line}>{line}</li>)}</ul> : slide.lines.map((line) => <p key={line}>{line}</p>)}
        {slide.figures.length > 0 && <dl>{slide.figures.map((f) => <div key={f.name}><dt>{f.name}</dt><dd>{f.value}</dd></div>)}</dl>}
        <ShownCharts {...shown} />
      </div>
      <footer><span>{draft && "Draft"}</span><span>{number}</span></footer>
    </li>
  );
}
