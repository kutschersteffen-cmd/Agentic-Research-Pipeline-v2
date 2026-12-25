import { PALETTES, type PaletteName } from "../../../components/charts/palettes";
import { Menu, MenuCheck, MenuItem } from "../../../components/ui/Menu";
import type { ChartStyle } from "./useChartStyle";

/** The colours of every chart, and whether the numbers stand on them. */
export function StyleMenu({ style, onStyle, className = "va-button" }: { style: ChartStyle; onStyle: (style: ChartStyle) => void; className?: string }) {
  return (
    <Menu label="Style" align="right" className={className}>
      <p>Chart colours</p>
      {(Object.keys(PALETTES) as PaletteName[]).map((name) => (
        <MenuItem key={name} stay on={style.palette === name} onClick={() => onStyle({ ...style, palette: name })}>
          <span className="va-colors" aria-hidden="true">{PALETTES[name].slice(0, 3).map((color) => <i key={color} style={{ background: color }} />)}</span>{name}
        </MenuItem>
      ))}
      <hr />
      <MenuCheck checked={style.values} onChange={(values) => onStyle({ ...style, values })}>Show values on charts</MenuCheck>
    </Menu>
  );
}
