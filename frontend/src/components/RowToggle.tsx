/** The disclosure button of a table row that opens a detail row. A row of a plain table cannot carry `aria-expanded`, so the state
 * lives here. Its triangle is drawn by CSS (`.row-toggle`), so the cell keeps its text. It has no handler of its own: the click (or Enter/Space) reaches the row's click, which toggles. */
export function RowToggle({ open, name }: { open: boolean; name: string }) {
  return <button type="button" className="link-button row-toggle" aria-expanded={open} aria-label={`Details of ${name}`}></button>;
}
