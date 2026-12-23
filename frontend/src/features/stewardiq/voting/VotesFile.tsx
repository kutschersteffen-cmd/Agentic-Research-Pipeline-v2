import type { ComponentProps } from "react";
import { FileStage } from "./FileStage";
import { fileSubtitle, hasChart, type Widget } from "./layouts";
import type { Look } from "./look";
import { InFileContext } from "./openDetails";
import { Content, WidgetTitle } from "./PageWidget";

type Drawn = Omit<ComponentProps<typeof Content>, "widget" | "look" | "onLook" | "onCompared">;
type Props = Drawn & Omit<ComponentProps<typeof FileStage>, "parts"> & { widgets: Widget[]; lookOf: (id: string) => Look; /** The selection in words. */ aboutOf: (widget: Widget) => string };

/** The widgets of a Voting Analytics page as a file. */
export function VotesFile({ widgets, lookOf, palette, format, aboutOf, onDrawn, onFailed, ...drawn }: Props) {
  const shared = { ...drawn, onLook: () => {}, onCompared: () => {} };
  const parts = widgets.map((w) => ({
    key: w.id, wide: w.size > 3,
    title: <WidgetTitle widget={w} filters={drawn.filters} selected={drawn.selected} comparing={drawn.comparing} />,
    about: [fileSubtitle(w, drawn.company !== undefined), aboutOf(w)],
    chart: hasChart(w.kind) ? <Content {...shared} widget={{ ...w, table: false }} look={lookOf(w.id)} /> : null,
    table: <Content {...shared} widget={{ ...w, table: true }} look={lookOf(w.id)} />,
  }));
  return <InFileContext.Provider value={true}><FileStage parts={parts} palette={palette} format={format} onDrawn={onDrawn} onFailed={onFailed} /></InFileContext.Provider>;
}
