import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { elementPng, lightTokens } from "../../../components/charts/elementPng";
import { paletteStyle, type PaletteName } from "../../../components/charts/palettes";
import { sheetOf, tableIn, type FileFormat, type Sheet } from "./files";

/** Draws the widgets of a file beside the visible page, in the light theme, and hands over what they show: for each one the rows of its
 * table and, when it has one, the picture of its chart. */

const STILL_MS = 200;
const PATIENCE_MS = 60_000;
/** The rules that draw a chart: ours, and the reset of the app. */
const CHART_RULES = /\.(wg|va)-|^\*/;

/** One widget of a file, drawn by the page it stands on. */
export type FilePart = { key: string; title: ReactNode; /** What it shows, in sentences. */ about: string[]; chart: ReactNode | null; wide: boolean; /** For a slide: a wide chart gets more room beside each other, so it is less tall. */ broad?: boolean; table: ReactNode };

export function FileStage({ parts, palette, format, words, short = false, onDrawn, onFailed }: {
  parts: FilePart[]; palette: PaletteName; format: FileFormat; /** Changes the words of the drawn widgets before they are read. */ words?: (stage: HTMLElement) => void; /** At most 100 rows of each table, also of one alone. */ short?: boolean; onDrawn: (sheets: Sheet[], stage: HTMLElement) => void; onFailed: (message: string) => void;
}) {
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
        sheets.push(sheetOf(title!.textContent!, parts[i].about, tableIn(table!), png, format, parts.length === 1 && !short));
      }
      return sheets;
    };
    const check = () => {
      if (over || stage.querySelector("[role=status]")) return;
      over = true;
      words?.(stage);
      read().then((sheets) => onDrawn(sheets, stage), () => onFailed("The file could not be made."));
    };
    const wait = () => { window.clearTimeout(still); still = window.setTimeout(check, STILL_MS); };
    const changes = new MutationObserver(wait);
    changes.observe(stage, { childList: true, subtree: true, characterData: true, attributes: true });
    wait();
    const late = window.setTimeout(() => { if (!over) { over = true; onFailed("The data for the file took too long to load. Try again."); } }, PATIENCE_MS);
    return () => { over = true; changes.disconnect(); window.clearTimeout(still); window.clearTimeout(late); };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a stage makes one file and is then removed
  }, []);
  const light = { ...lightTokens(), ...paletteStyle(palette), colorScheme: "light" } as CSSProperties;
  return createPortal(
    <div className="va-file" ref={place} aria-hidden="true" inert>
      {parts.map((p) => (
        <section key={p.key}>
          <h2>{p.title}</h2>
          {p.chart && <div className="va-file-chart" data-wide={p.wide || undefined} data-broad={p.broad || undefined} style={light}>{p.chart}</div>}
          <div className="va-file-table">{p.table}</div>
        </section>
      ))}
    </div>,
    document.body,
  );
}
