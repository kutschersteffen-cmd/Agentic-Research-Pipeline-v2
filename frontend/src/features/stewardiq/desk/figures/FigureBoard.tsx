import "../../../../styles/voting.css";
import "./figures.css";
import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { paletteStyle } from "../../../../components/charts/palettes";
import { ShowSwitch, WidgetFrame } from "../../../../components/charts/widget/Widget";
import { WidgetGrid } from "../../../../components/charts/widget/WidgetGrid";
import { SidePanel } from "../../../../components/workbench/SidePanel";
import { detailOf } from "../../../../lib/board";
import { PanelHideContext } from "../../../../lib/contextPanel";
import { useMe } from "../../../../lib/reviewer";
import { useStableCallback } from "../../../../lib/useStableCallback";
import { Ask } from "../../voting/Ask";
import { FileItems } from "../../voting/FileItems";
import { FileStage } from "../../voting/FileStage";
import { saveFile, type FileFormat, type Sheet } from "../../voting/files";
import { Menu } from "../../voting/Menu";
import { StyleMenu } from "../../voting/StyleMenu";
import { useChartStyle } from "../../voting/useChartStyle";
import { useToast } from "../../voting/useToast";
import { Waiting } from "../DeskPage";
import { useThemeNames } from "../standardsApi";
import { useFigures } from "./api";
import { BehindPanel } from "./BehindPanel";
import { FIRST_YEAR, contentOf, type Behind, type Kind, type Shown } from "./content";
import { MOST_WIDGETS, READY_MADE, useDraft, type BoardWidget, type Place } from "./useDraft";
import { WidgetBody, isHidden } from "./WidgetBody";
import { AddPanel, EditPanel, SavePanel } from "./WidgetPanels";
import { Icon } from "../../../../components/Icon";

type Compare = "" | "prev" | "all";
type Panel = { kind: "add" | "save" } | { kind: "edit"; id: string } | { kind: "behind"; behind: Behind };
const PANEL_TITLES = { add: "Add widget", save: "Save dashboard", edit: "Edit widget" };
const WIDTHS: (2 | 3 | 4 | 6)[] = [2, 3, 4, 6];

const comparedYears = (year: number, compare: Compare): number[] =>
  compare === "all" ? Array.from({ length: year - FIRST_YEAR + 1 }, (_, i) => year - i) : compare === "prev" ? [year, year - 1] : [year];

/** The figures of the chosen years. While others load, the last complete ones stay on the page. */
function useShown(year: number, compare: Compare, place: Place, onOpen: (behind: Behind) => void) {
  const years = comparedYears(year, compare);
  const query = useFigures([...years, ...(!compare && year > FIRST_YEAR ? [year - 1] : [])]);
  const { figures } = query;
  const n = years.length;
  const themes = useThemeNames();
  const complete = useMemo((): Shown | null => figures && {
    years: figures.slice(0, n), before: figures[n], counts: place === "companies" ? "list" : "engagements", themes, onOpen,
  }, [figures, n, place, themes, onOpen]);
  const kept = useRef(complete);
  if (complete) kept.current = complete;
  return { shown: kept.current, query };
}

/** A dashboard of widgets over the engagement figures, for `Reports > Figures` and for the charts of the page Companies. The address
 * holds the year, the comparison and the dashboard. */
export function FigureBoard({ place, year, years, onYear, lead, after }: {
  place: Place; year: number; years: number[]; onYear: (year: number) => void; /** A line below the bar; the choice of the dashboard then stands at its end, */ lead?: ReactNode; /** and this behind it. */ after?: ReactNode;
}) {
  const [params, setParams] = useSearchParams();
  const put = (name: string, value: string | null) => setParams((now) => {
    const next = new URLSearchParams(now);
    if (value) next.set(name, value); else next.delete(name);
    return next;
  }, { replace: true });
  const asked = params.get("compare");
  const compare: Compare = year > FIRST_YEAR && (asked === "prev" || asked === "all") ? asked : "";
  const board = useDraft(place, params.get("dashboard"), (key) => put("dashboard", key));
  const [style, setStyle] = useChartStyle();
  const [panel, setPanel] = useState<Panel | null>(null);
  const hidePanel = useContext(PanelHideContext);
  const close = () => { setPanel(null); hidePanel(); };
  const openBehind = useStableCallback((behind: Behind) => setPanel({ kind: "behind", behind }));
  const { shown, query } = useShown(year, compare, place, openBehind);
  const [said, setSaid] = useToast();
  const [leaving, setLeaving] = useState<string | null>(null);
  /** The file that is being made. `read`: its widgets are drawn and read, the server writes it. */
  const [file, setFile] = useState<{ format: FileFormat; title: string; widgets: BoardWidget[]; read?: boolean } | null>(null);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  const added = useRef<string | null>(null);
  useEffect(() => {
    if (added.current) document.querySelector(`[data-cell="${added.current}"]`)?.scrollIntoView({ block: "center" });
    added.current = null;
  });

  const { draft } = board;
  const widgets = draft?.widgets ?? [];
  const edited = panel?.kind === "edit" ? widgets.find((w) => w.id === panel.id) : undefined;
  const pick = (key: string) => { close(); if (draft?.edited) setLeaving(key); else board.open(key); };
  const add = (kind: Kind) => { const id = board.add(kind); added.current = id; setPanel({ kind: "edit", id }); };
  const makeFile = file || !shown ? null : (format: FileFormat, title: string, of: BoardWidget[]) => { setFile({ format, title, widgets: of }); setSaid({ text: "The file is being made.", lasting: true }); };
  const endFile = (text: string) => { setFile(null); setSaid({ text }); };
  const sendFile = (sheets: Sheet[]) => {
    setFile({ ...file!, read: true });
    const color = String((paletteStyle(style.palette) as Record<string, string>)["--d0"]);
    const scope = [draft!.title, comparedYears(year, compare).join(", ")].join(". ");
    saveFile(file!.format, { title: file!.title, scope_text: scope, widgets: sheets, color }, `engagement-figures-${year}`).then(() => endFile("The file is saved."), (e: unknown) => endFile(detailOf(e)));
  };

  const dashboards = (
    <select aria-label="Dashboard" value={draft?.own?.id ?? draft?.title ?? ""} onChange={(e) => pick(e.target.value)}>
      {Object.keys(READY_MADE[place]).map((name) => <option key={name} value={name}>{name}</option>)}
      {board.own.length > 0 && <optgroup label="Own dashboards">{board.own.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}</optgroup>}
    </select>
  );
  return (
    <div className="fg-board" style={paletteStyle(style.palette)}>
      <div className="pf-filters dk-bar">
        {!lead && dashboards}
        <select aria-label="Year" value={year} onChange={(e) => { close(); onYear(Number(e.target.value)); }}>{years.map((y) => <option key={y} value={y}>{`Year ${y}`}</option>)}</select>
        <select aria-label="Compare years" value={compare} disabled={year <= FIRST_YEAR} onChange={(e) => put("compare", e.target.value || null)}>
          <option value="">No comparison</option>
          <option value="prev">{`With ${year - 1}`}</option>
          <option value="all">{`All years since ${FIRST_YEAR}`}</option>
        </select>
        <span className="pf-end wg-actions">
          {mayChange && draft && (draft.edited || draft.own) && <button type="button" className="wg-button" onClick={() => setPanel({ kind: "save" })}><Icon name="Save" />Save</button>}
          <StyleMenu className="wg-button" style={style} onStyle={setStyle} />
          <Menu className="wg-button" icon="Download" label="Export" align="right">
            {(done) => <><p>All widgets of the dashboard</p><FileItems save={makeFile && widgets.length ? (format) => makeFile(format, `Engagement figures ${year}`, widgets) : null} close={done} /></>}
          </Menu>
          <button type="button" className="wg-button" disabled={!draft || widgets.length >= MOST_WIDGETS} onClick={() => setPanel({ kind: "add" })}><Icon name="Add" />Add widget</button>
        </span>
      </div>
      {lead && <div className="dk-lead">{lead}<span className="fg-choice">{dashboards}{after}</span></div>}
      {query.error || !shown ? <Waiting query={query} /> : null}
      {shown && draft && (
        <>
          {!widgets.length && <p className="wg-note">This dashboard is empty. Add the first widget.</p>}
          <WidgetGrid items={widgets.map((w) => ({ id: w.id, title: w.title, width: w.size, widths: w.kind === "key_figures" ? [6] : WIDTHS }))}
            onChange={(placed) => board.change(placed.map(({ id, width }) => ({ ...widgets.find((w) => w.id === id)!, size: width })))}>
            {(id, grip) => {
              const w = widgets.find((x) => x.id === id)!;
              if (isHidden(w.kind, shown)) return <p className="wg-note">You may not see holdings.</p>;
              const controls = (
                <>
                  {w.kind !== "key_figures" && <ShowSwitch show={w.table ? "table" : "chart"} onShow={(show) => board.replace(id, { table: show === "table" })} />}
                  <button type="button" className="wg-button" aria-pressed={edited === w} onClick={() => (edited === w ? close() : setPanel({ kind: "edit", id }))}><Icon name="Edit" />Edit</button>
                </>
              );
              return (
                <WidgetFrame title={w.title} subtitle={w.kind === "key_figures" ? undefined : contentOf(w.kind, shown).subtitle} grip={grip} editing={edited === w} controls={controls}>
                  <WidgetBody widget={w} shown={shown} values={style.values} />
                </WidgetFrame>
              );
            }}
          </WidgetGrid>
          {shown.years.some((y) => y.simulated) && <p className="muted fg-example">Some entries are example data.</p>}
        </>
      )}
      {panel && shown && draft && (panel.kind !== "edit" || edited) && (
        <SidePanel title={panel.kind === "behind" ? panel.behind.title : PANEL_TITLES[panel.kind]} tab={panel.kind === "behind" ? "Details" : panel.kind === "save" ? "Dashboard" : "Widget"} onClose={close}>
          {panel.kind === "behind" && <BehindPanel behind={panel.behind} />}
          {panel.kind === "add" && <AddPanel widgets={widgets} onAdd={add} />}
          {panel.kind === "save" && <SavePanel place={place} board={board} onDone={(text) => { close(); setSaid({ text }); }} />}
          {edited && (
            <EditPanel key={edited.id} widget={edited} shown={shown} mayChange={mayChange} onChange={(part) => board.replace(edited.id, part)} onDone={close} onRemove={() => { board.remove(edited.id); close(); }}
              onMove={{ earlier: widgets[0] === edited ? null : () => board.move(edited.id, -1), later: widgets.at(-1) === edited ? null : () => board.move(edited.id, 1) }}
              save={makeFile && ((format) => makeFile(format, `${edited.title}, ${year}`, [edited]))} />
          )}
        </SidePanel>
      )}
      {leaving && <Ask title="Open without saving?" text={`Your changes to “${draft?.title}” are not saved yet.`} yes="Open without saving" onYes={() => board.open(leaving)} onClose={() => setLeaving(null)} />}
      {file && !file.read && shown && (
        <FileStage format={file.format} palette={style.palette} onDrawn={sendFile} onFailed={endFile} parts={file.widgets.map((w) => {
          const body = (table: boolean) => (isHidden(w.kind, shown) ? <p className="wg-note">You may not see holdings.</p> : <WidgetBody widget={{ ...w, table }} shown={shown} values={style.values} />);
          return {
            key: w.id, title: w.title, wide: w.size > 3, table: body(true), chart: w.kind === "key_figures" || isHidden(w.kind, shown) ? null : body(false),
            about: [(w.kind !== "key_figures" && contentOf(w.kind, shown).subtitle) || "", shown.years.map((y) => y.year).join(", ")],
          };
        })} />
      )}
      <div className="va-toast" role="status" data-shown={said !== null || undefined}>{said?.text}</div>
    </div>
  );
}
