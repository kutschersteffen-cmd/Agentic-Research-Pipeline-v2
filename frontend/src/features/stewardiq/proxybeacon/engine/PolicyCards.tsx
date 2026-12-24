import { Icon } from "../../../../components/Icon";
import { HOUSE, type VotingPolicy } from "../policies";
import { IconButton } from "./ui";

// The policies as small cards: name, status, description, rules on, copy, rename, delete. Choosing a card changes only what a person sees.

const HOUSE_TEXT = "Your house guideline. If a required value is missing, an analyst decides.";
const statusWord = (p: VotingPolicy): string => (p.status === "active" ? "In force" : p.status === "waiting" ? "Waiting for release" : p.example ? "Example" : "Draft");

type Props = {
  policies: VotingPolicy[]; viewing: VotingPolicy; canWrite: boolean; changed: boolean;
  onChoose: (p: VotingPolicy) => void; onCopy: (p: VotingPolicy) => void; onRename: (p: VotingPolicy) => void; onDelete: (p: VotingPolicy) => void;
  onNew: () => void; onExamples: () => void; examples: boolean;
};

/** The house policy first, then the examples in the order of the prototype, then the person's own. */
const EXAMPLES = ["Strict Board", "Longer Auditor Tenure", "Custom Policy"];
const rank = (p: VotingPolicy): number => (p.name === HOUSE ? -1 : EXAMPLES.indexOf(p.name) >= 0 ? EXAMPLES.indexOf(p.name) : EXAMPLES.length);

export function PolicyCards({ policies, viewing, canWrite, changed, onChoose, onCopy, onRename, onDelete, onNew, onExamples, examples }: Props) {
  return (
    <section aria-label="Policies" className="pe-policies">
      <div className="pe-cards">
        {[...policies].sort((a, b) => rank(a) - rank(b)).map((p) => {
          const on = p.version === viewing.version;
          const house = p.name === HOUSE;
          return (
            <article key={p.version} className="pe-card pe-policy" data-box="card" data-viewing={on || undefined}>
              <button type="button" className="pe-policy-pick" aria-pressed={on} onClick={() => onChoose(p)}>
                <span className="pe-policy-name"><Icon name="Policy" />{p.name}</span>
                <span className="pe-policy-status">
                  <span data-status={p.status === "waiting" ? "waiting" : undefined}>{statusWord(p)}</span>
                  {on && <span className="pe-viewing">Viewing</span>}
                  {on && changed && <span className="pd-quiet">Unsaved changes</span>}
                </span>
                {(p.description || (house && HOUSE_TEXT)) && <span className="pe-policy-text">{p.description || HOUSE_TEXT}</span>}
              </button>
              <div className="pe-policy-foot">
                <span className="pd-quiet">{house && p.rules_total === 0 ? "Built-in limits" : `${p.rules_on} of ${p.rules_total} rules on`}</span>
                <span className="pe-rule-actions">
                  <IconButton icon="Copy" label={`Copy ${p.name}`} disabled={!canWrite} onClick={() => onCopy(p)} />
                  {!house && <IconButton icon="Edit" label={`Rename ${p.name}`} disabled={!canWrite || p.status === "waiting"} onClick={() => onRename(p)} />}
                  {!house && <IconButton icon="Remove" danger label={`Delete ${p.name}`} disabled={!canWrite || p.status === "waiting"} onClick={() => onDelete(p)} />}
                </span>
              </div>
            </article>
          );
        })}
      </div>
      <div className="pe-cards-foot pd-dockrow">
        {canWrite && <button type="button" className="secondary" onClick={onNew}><Icon name="Add" />New policy</button>}
        {canWrite && examples && <button type="button" className="secondary" onClick={onExamples}>Add the example policies</button>}
      </div>
    </section>
  );
}
