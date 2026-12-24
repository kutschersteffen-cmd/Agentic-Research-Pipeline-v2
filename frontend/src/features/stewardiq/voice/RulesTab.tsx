import type { ReactNode } from "react";
import type { S } from "../../../types";
import { CASES, CLUES, LEVELS, ROLES } from "./ruleTexts";
import { GOAL_TYPES } from "./voice";

function Rows({ title, note, heads, rows, children }: { title: string; note?: string; heads: string[]; rows: string[][]; children?: ReactNode }) {
  return (
    <section>
      <h2>{title} {note && <span className="muted">{note}</span>}</h2>
      <table className="vo-table vo-rule">
        <thead><tr>{heads.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map(([name, ...cells]) => <tr key={name}><th scope="row">{name}</th>{cells.map((text, i) => <td key={i} data-head={heads[i + 1]}>{text}</td>)}</tr>)}</tbody>
      </table>
      {children}
    </section>
  );
}

const TEST_HEADS = ["Test", "Yes when", "Field in ARP", "No when", "No data when", "FIR wording"];
const OURS = "Our setting";

function Levels() {
  return (
    <section>
      <h2>Levels <span className="muted">Every test is a yes or no. The level is the highest one whose tests are all yes.</span></h2>
      <table className="vo-table vo-rule vo-tests">
        <thead><tr>{TEST_HEADS.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        {LEVELS.map((level) => (
          <tbody key={level.title}>
            <tr className="vo-group"><th scope="rowgroup" colSpan={6}>{level.title} <span className="muted">{level.needs}</span></th></tr>
            {level.tests.map((t) => (
              <tr key={t.id}>
                <th scope="row">{t.id}<small>{t.name}</small></th>
                {[t.yes, t.field, t.no, t.noData, t.fir].map((text, i) => <td key={i} data-head={TEST_HEADS[i + 1]}>{text}</td>)}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
      <p className="muted">Counted contact: linked to the goal, with a date, and one of these: call, meeting, board call, AGM question, formal letter, e-mail. Drafts and internal notes never count.</p>
    </section>
  );
}

/** The tab `Rules`: when each test is yes, no or without data, and which numbers and lists are ours. */
export function RulesTab({ rule, requests }: { rule: S["RuleLimits"]; requests: S["RequestOut"][] }) {
  const settings = [
    ["Clues needed for 4A", `${rule.clues_needed} of 5`], ["Clues from the company among them", String(rule.company_clues_needed)],
    ["Shortest time to the change", `${rule.min_days} days`], ["Longest time after the last contact", `${rule.max_days} days`],
    ["Contact days for clue 1", "3"], ["Contact days about an obstacle", "2"],
  ];
  const types = GOAL_TYPES.map((type) => [type, requests.filter((r) => r.goal_type === type).map((r) => r.text).join(", ")]);
  return (
    <div className="vo-rules">
      <Levels />
      <div className="vo-pair">
        <Rows title="Clues for 4A" note={OURS} heads={["Clue", "Yes when", "Field in ARP"]} rows={CLUES} />
        <Rows title="Our settings" heads={["Setting", "Value"]} rows={settings}><p className="muted">FIR gives no number for these.</p></Rows>
      </div>
      <div className="vo-pair">
        <Rows title="Goal type" note={OURS} heads={["Type", "Requests"]} rows={types}><p className="muted">A person picks the request of a goal, and the type comes with it.</p></Rows>
        <Rows title="Role" note={OURS} heads={["Role", "Yes when"]} rows={ROLES} />
      </div>
      <Rows title="Special cases" heads={["Case", "Result"]} rows={CASES} />
      <p>Reporting carried out in accordance with the FIR – engagement assessment method VOICE.</p>
    </div>
  );
}
