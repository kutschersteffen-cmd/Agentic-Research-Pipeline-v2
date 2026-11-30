export interface FlowCard {
  key: string;
  label: string;
  value: string;
  line: string;
  open: boolean;
  /** The quote the value was read from, and the line under it. */
  passage: string | null;
  passageLabel: string;
  passageLine: string;
  passageBad: boolean;
}

/** The whole flow of one company: the company, its values and the passage each was read from. A value or a passage is clicked to look at it. */
export function FieldFlow({ company, cards, selectedKey, onSelect, onPassage }: {
  company: string;
  cards: FlowCard[];
  selectedKey: string;
  onSelect: (key: string) => void;
  onPassage: (key: string) => void;
}) {
  return (
    <div className="field-flow">
      <div className="field-flow-company"><span className="field-flow-kicker">COMPANY</span><strong>{company}</strong></div>
      <ol className="field-flow-cards" aria-label={`Values of ${company}`}>
        {cards.map((c) => (
          <li key={c.key} className="field-flow-row">
            <button type="button" className={`field-card${c.open ? " argus-tile-await" : ""}`} aria-current={c.key === selectedKey ? "true" : undefined} onClick={() => onSelect(c.key)}>
              <span className="field-flow-kicker">{c.label}</span>
              <span className="field-card-value">{c.value}</span>
              <span className={`field-card-line${c.open ? " await-text" : ""}`}>{c.line}</span>
            </button>
            <span className="field-flow-link" aria-hidden="true" />
            <button type="button" className={`passage-card${c.passageBad ? " passage-card-bad" : ""}`} aria-label={`Passage for ${c.label}`} disabled={!c.passage} onClick={() => onPassage(c.key)}>
              <span className="field-flow-kicker">{c.passageLabel}</span>
              <span className="passage-card-text">{c.passage ?? "No passage"}</span>
              <span className="field-card-line">{c.passageLine}</span>
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
