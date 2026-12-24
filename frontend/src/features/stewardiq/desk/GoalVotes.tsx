import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useGoalVotes, useVoteChange, voteActions } from "./engagementApi";
import { itemText, SAYS, voteText, type Line } from "./voteWords";

type RowProps = { engagementId: string; line: Line; onDecide?: (line: Line) => void };

function VoteRow({ engagementId, line, onDecide }: RowProps) {
  const back = useVoteChange(engagementId);
  const { items, note, state } = line;
  return (
    <tr>
      <td className="dk-day">{dayMonth(line.day)}{line.ahead && <small>Next meeting</small>}</td>
      <td className="dk-of">{items.length === 1 ? items[0].text : <details><summary>{items.length} items</summary><ul>{items.map((i) => <li key={`${i.item_id} ${i.vote}`}>{itemText(i)}</li>)}</ul></details>}</td>
      <td>{voteText(line)}</td>
      <td className="dk-of">
        <span className={state === "to_check" ? "dk-amber" : undefined}>{SAYS[state]}</span>
        {state === "to_check" && <small>With the board, but the goal is open</small>}
        {note && state !== "fits" && <>{note.text && <small>{note.text}</small>}<small>{note.by}, {dayMonth(note.at)}</small></>}
        {back.isError && <small className="error-text" role="alert">{detailOf(back.error)}</small>}
      </td>
      <td className="dk-act">
        {onDecide && state === "to_check" && <button type="button" className="wg-button" onClick={() => onDecide(line)}>{line.ahead ? "Decide" : "Add reason"}</button>}
        {onDecide && (state === "explained" || state === "other_topic") && (
          <button type="button" className="link-button" disabled={back.isPending} onClick={() => back.mutate(() => voteActions.takeBack(engagementId, line.meeting_id))}>Take back</button>
        )}
      </td>
    </tr>
  );
}

/** How we voted, and are going to vote, on the topic of the goal. Nothing stands here for a goal without a topic of a ballot. */
export function GoalVotes({ engagementId, onDecide }: { engagementId: string; onDecide?: (line: Line) => void }) {
  const votes = useGoalVotes(engagementId);
  if (votes.isError) return <p className="error-text" role="alert">{detailOf(votes.error)}</p>;
  if (!votes.data?.topics.length) return null;
  return (
    <section>
      <h2>Votes on this goal</h2>
      {votes.data.lines.length === 0 ? <p className="muted">No item of a shareholder meeting belongs to this goal yet.</p> : (
        <table className="co-table dk-table dk-plain dk-votes">
          <thead><tr><th scope="col">Meeting</th><th scope="col">Item</th><th scope="col">Our vote</th><th scope="col">Vote and goal</th><th aria-label="Action" /></tr></thead>
          <tbody>{votes.data.lines.map((line) => <VoteRow key={line.meeting_id} engagementId={engagementId} line={line} onDecide={onDecide} />)}</tbody>
        </table>
      )}
    </section>
  );
}
