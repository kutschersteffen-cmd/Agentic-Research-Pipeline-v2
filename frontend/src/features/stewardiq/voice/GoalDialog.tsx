import { useState } from "react";
import { Modal } from "../../../components/ui/Modal";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { Waiting } from "../desk/DeskPage";
import { useVoiceChange, useVoiceGoal, type Detail } from "./api";
import { LinkedRows, StoredRecords, UnlinkedRows, type Change } from "./GoalRecords";
import { Mark } from "./Mark";
import { RecordForm } from "./RecordForm";
import { classText, CRITERIA, levelText, ROLE_WORDS } from "./voice";

function Summary({ goal }: { goal: Detail }) {
  const facts = [["Level", levelText(goal)], ["Goal type", goal.goal_type ?? "Not recorded"], ["Role", ROLE_WORDS[goal.role]], ["Class", classText(goal)]];
  return (
    <>
      <p className="muted">{goal.company}. {goal.open ? "Open" : goal.closed_on ? `Closed on ${dayMonth(goal.closed_on)}` : "Closed"}</p>
      <dl className="vo-summary">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      {goal.missing && <p className="dk-amber">{goal.missing}{goal.missing.endsWith(".") ? "" : "."}</p>}
    </>
  );
}

const TESTS_OF: Record<string, string[]> = { obstacle: ["4.1"], recognised: ["4.1"] };

/** The six criteria with their tests; 4.1 stands under each of the three it belongs to. */
function Tests({ goal }: { goal: Detail }) {
  return CRITERIA.map((c) => (
    <section key={c.id} aria-label={c.name}>
      <h4>{c.name} <span className="muted">Level {c.level}</span></h4>
      {goal.tests.filter((t) => t.criterion === c.id || TESTS_OF[c.id]?.includes(t.id)).map((t) => (
        <div key={t.id} className="vo-test">
          <Mark state={t.state} /><span className="muted">{t.id} {t.name}</span>
          <div>{t.text}{t.id === "4A.1" && <ul>{goal.clues.map((x) => <li key={x.id}><Mark state={x.state} /><span>{x.id} {x.name}: {x.text}</span></li>)}</ul>}</div>
        </div>
      ))}
    </section>
  ));
}

function Content({ goal, requests, mayChange }: { goal: Detail; requests: S["RequestOut"][]; mayChange: boolean }) {
  const mutation = useVoiceChange(goal.objective_id);
  const [added, setAdded] = useState(0); // a stored record empties the form
  const change: Change = { goal, mayChange, pending: mutation.isPending, run: (send, done) => mutation.mutate(send, { onSuccess: done }) };
  return (
    <div className="vo-dialog dk-page">
      <Summary goal={goal} />
      <Tests goal={goal} />
      {mutation.isError && <p className="error-text" role="alert">{detailOf(mutation.error)}</p>}
      <UnlinkedRows change={change} />
      <LinkedRows change={change} />
      <StoredRecords change={change} requests={requests} />
      {mayChange && <RecordForm key={added} again={added > 0} change={change} requests={requests} onAdded={() => setAdded(added + 1)} />}
    </div>
  );
}

/** One goal: its level, every test with the record that answers it, and what a person can add. */
export function GoalDialog({ id, requests, onClose }: { id: string; requests: S["RequestOut"][]; onClose: () => void }) {
  const query = useVoiceGoal(id);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  const goal = query.data;
  return (
    <Modal title={goal?.goal || "Goal"} onClose={onClose} tools={goal && <a className="vo-open" href={`#/engagements/${encodeURIComponent(goal.engagement_id)}`}>Open engagement</a>}>
      <Waiting query={query} />
      {goal && <Content goal={goal} requests={requests} mayChange={mayChange} />}
    </Modal>
  );
}
