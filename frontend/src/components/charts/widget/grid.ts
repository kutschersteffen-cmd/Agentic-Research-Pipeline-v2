/** Order and widths of the widgets in a grid (WidgetGrid.tsx). */

/** Of the six columns of a widget grid. */
export type WidgetWidth = 2 | 3 | 4 | 6;
export const WIDTH_LABEL: Record<WidgetWidth, string> = { 2: "One third", 3: "Half", 4: "Two thirds", 6: "Full" };

export function moved<T extends { id: string }>(items: T[], id: string, to: number): T[] {
  const item = items.find((i) => i.id === id);
  const others = items.filter((i) => i.id !== id);
  return item ? [...others.slice(0, to), item, ...others.slice(to)] : items;
}

export const nearestWidth = (columns: number, widths: readonly WidgetWidth[]) =>
  widths.reduce((best, w) => (Math.abs(w - columns) < Math.abs(best - columns) ? w : best));
