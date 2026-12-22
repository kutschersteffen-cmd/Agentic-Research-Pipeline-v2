import { PALETTES, type PaletteName } from "../../../components/charts/palettes";
import { SidePanel } from "../../../components/workbench/SidePanel";
import type { ChartStyle } from "./chartStyle";

export function StylePanel({ style, onChange, onClose }: { style: ChartStyle; onChange: (style: ChartStyle) => void; onClose: () => void }) {
  return (
    <SidePanel title="Style" tab="Style" onClose={onClose}>
      <div className="wg-edit">
        <div className="pf-palettes" role="group" aria-label="Chart colours">
          {(Object.keys(PALETTES) as PaletteName[]).map((name) => (
            <button key={name} type="button" className="wg-button" aria-pressed={name === style.palette} onClick={() => onChange({ ...style, palette: name })}>
              <span aria-hidden="true">{PALETTES[name].slice(0, 4).map((color) => <i key={color} style={{ background: color }} />)}</span>
              {name}
            </button>
          ))}
        </div>
        <label className="pf-check">
          <input type="checkbox" checked={style.values} onChange={(e) => onChange({ ...style, values: e.target.checked })} />
          Show values on charts
        </label>
        <p className="muted">Applies to every chart in Portfolios, in this browser.</p>
        <button type="button" className="wg-done" onClick={onClose}>Done</button>
      </div>
    </SidePanel>
  );
}
