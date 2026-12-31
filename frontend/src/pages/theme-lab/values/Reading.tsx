import type { ThemeValues } from "./valuesApi";
import { isReading, missingText } from "./valuesLogic";

/** Above both tabs while not every value is read: how far it is, or what is left. The numbers below then stand for what was read so far. */
export function Reading({ view }: { view: ThemeValues }) {
  if (isReading(view)) return <p role="status">ARP is reading the values: {view.done ?? 0} of {view.total ?? 0} companies are done.</p>;
  return view.missing > 0 ? <p role="status">{missingText(view.missing)}</p> : null;
}
