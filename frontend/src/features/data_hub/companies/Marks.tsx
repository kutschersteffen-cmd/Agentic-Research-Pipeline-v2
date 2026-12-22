/** Opens the source of a stored value; `el` gets the focus back afterwards. */
export type OpenFact = (factId: number, el: HTMLElement) => void;

/** `mapped`, `simulated` and `pending_review` read as a small label next to a value. */
export const Marks = ({ marks }: { marks: string[] }) => (
  <>{marks.map((m) => <small key={m} className="ledger-mark">{m.replace("_", " ")}</small>)}</>
);
