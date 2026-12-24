import { PALETTES, type PaletteName } from "../../../components/charts/palettes";
import { Menu, MenuItem } from "./Menu";
import type { ChartStyle } from "./useChartStyle";

/** The colours of every chart, and whether the numbers stand on them. */
export function StyleMenu({ style, onStyle, className }: { style: ChartStyle; onStyle: (style: ChartStyle) => void; className?: string }) {
  return (
    <Menu icon="Style" label="Style" align="right" className={className}>
      {() => (
        <>
          <p>Chart colours</p>
          {(Object.keys(PALETTES) as PaletteName[]).map((name) => (
            <MenuItem key={name} on={style.palette === name} onClick={() => onStyle({ ...style, palette: name })}>
              <span className="va-colors" aria-hidden="true">{PALETTES[name].slice(0, 3).map((color) => <i key={color} style={{ background: color }} />)}</span>{name}
            </MenuItem>
          ))}
          <hr />
          <label className="va-check"><input type="checkbox" checked={style.values} onChange={(e) => onStyle({ ...style, values: e.target.checked })} />Show values on charts</label>
        </>
      )}
    </Menu>
  );
}
