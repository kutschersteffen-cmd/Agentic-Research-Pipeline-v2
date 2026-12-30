import "./ui.css";

/** Under a filtered list: how many rows the filters leave out, and the way back to all of them. */
export function HiddenRows({ hidden, unit, onShowAll }: { hidden: number; unit: [one: string, many: string]; onShowAll: () => void }) {
  // The button goes with the line, so the keyboard stays on the page instead of falling back to its start.
  const showAll = () => { onShowAll(); document.getElementById("main")?.focus({ preventScroll: true }); };
  if (hidden <= 0) return null;
  return (
    <p className="ui-hidden">
      <span role="status">{hidden.toLocaleString("en-US")} {unit[hidden === 1 ? 0 : 1]} hidden by filters.</span>
      <button type="button" className="secondary" onClick={showAll}>Show all</button>
    </p>
  );
}
