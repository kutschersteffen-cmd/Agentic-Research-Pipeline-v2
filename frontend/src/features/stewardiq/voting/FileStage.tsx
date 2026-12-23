import { useEffect, useRef, type ComponentProps, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { elementPng, lightTokens } from "../../../components/charts/elementPng";
import { paletteStyle, type PaletteName } from "../../../components/charts/palettes";
import { sheetOf, tableIn, type FileFormat, type Sheet } from "./files";
import { fileSubtitle, hasChart, type Widget } from "./layouts";
import type { Look } from "./look";
import { InFileContext } from "./openDetails";
import { Content, WidgetTitle } from "./PageWidget";

/** Draws the widgets of a file beside the visible page, in the light theme, and hands over what they show: for each one the rows of its
 * table and, when it has one, the picture of its chart. */

const STILL_MS = 200;
const PATIENCE_MS = 60_000;
/** The rules that draw a chart: ours, and the reset of the app. */
const CHART_RULES = /\.(wg|va)-|^\*/;

type Drawn = Omit<ComponentProps<typeof Content>, "widget" | "look" | "onLook" | "onCompared">;
type Props = Drawn & {
  widgets: Widget[]; lookOf: (id: string) => Look; palette: PaletteName; format: FileFormat; /** The selection in words. */ aboutOf: (widget: Widget) => string;
  onDrawn: (sheets: Sheet[]) => void; onFailed: (message: string) => void;
};

export function FileStage({ widgets, lookOf, palette, format, aboutOf, onDrawn, onFailed, ...drawn }: Props) {
  const place = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const stage = place.current!;
    let over = false;
    let still = 0;
    const read = async () => {
      const sheets: Sheet[] = [];
      for (const [i, part] of Array.from(stage.children).entries()) {
        const [title, chart, table] = ["h2", ".va-file-chart", ".va-file-table"].map((s) => part.querySelector<HTMLElement>(s));
        const png = chart?.querySelector("svg, .va-cards") ? await elementPng(chart, CHART_RULES) : null;
        sheets.push(sheetOf(title!.textContent!, [fileSubtitle(widgets[i], drawn.company !== undefined), aboutOf(widgets[i])], tableIn(table!), png, format, widgets.length === 1));
      }
      return sheets;
    };
    const check = () => {
      if (over || stage.querySelector("[role=status]")) return;
      over = true;
      read().then(onDrawn, () => onFailed("The file could not be made."));
    };
    const wait = () => { window.clearTimeout(still); still = window.setTimeout(check, STILL_MS); };
    const changes = new MutationObserver(wait);
    changes.observe(stage, { childList: true, subtree: true, characterData: true, attributes: true });
    wait();
    const late = window.setTimeout(() => { if (!over) { over = true; onFailed("The votes for the file took too long to load. Try again."); } }, PATIENCE_MS);
    return () => { over = true; changes.disconnect(); window.clearTimeout(still); window.clearTimeout(late); };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a stage makes one file and is then removed
  }, []);
  const light = { ...lightTokens(), ...paletteStyle(palette), colorScheme: "light" } as CSSProperties;
  const shared = { ...drawn, onLook: () => {}, onCompared: () => {} };
  return createPortal(
    <InFileContext.Provider value={true}>
      <div className="va-file" ref={place} aria-hidden="true" inert>
        {widgets.map((w) => (
          <section key={w.id}>
            <h2><WidgetTitle widget={w} filters={drawn.filters} selected={drawn.selected} comparing={drawn.comparing} /></h2>
            {hasChart(w.kind) && <div className="va-file-chart" data-wide={w.size > 3 || undefined} style={light}><Content {...shared} widget={{ ...w, table: false }} look={lookOf(w.id)} /></div>}
            <div className="va-file-table"><Content {...shared} widget={{ ...w, table: true }} look={lookOf(w.id)} /></div>
          </section>
        ))}
      </div>
    </InFileContext.Provider>,
    document.body,
  );
}
