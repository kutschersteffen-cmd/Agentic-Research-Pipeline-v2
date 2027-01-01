import { useEffect, useRef, useState } from "react";
import { ANSWER_LIMIT_MS } from "../api/answerLimit";
import { detailOf } from "../lib/board";
import { COULD_NOT_SAVE, saveFailure } from "../lib/saveError";

/** Whether a save has waited 30 seconds for its answer. `press()` starts the count at the press that sent the form (and anew at every press);
 * `waiting` is the form's own pending state, so a press that sent nothing says nothing. Becomes false again as soon as the answer comes. */
export function useNoAnswer(waiting: boolean) {
  const [late, setLate] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const press = () => {
    clearTimeout(timer.current);
    setLate(false);
    timer.current = setTimeout(() => setLate(true), ANSWER_LIMIT_MS);
  };
  useEffect(() => {
    if (waiting) return;
    clearTimeout(timer.current);
    setLate(false);
  }, [waiting]);
  useEffect(() => () => clearTimeout(timer.current), []);
  return { late: late && waiting, press };
}

/** What a form says above its buttons when its save got no answer. `list` is where the person sees whether it was stored. */
export function NoAnswer({ list }: { list: string }) {
  return (
    <p className="error-text" role="alert">
      No answer yet. It may have been saved. Your text is still here. <a href={list} target="_blank" rel="noreferrer">See the list</a> before you save again.
    </p>
  );
}

/** What a form says above its buttons when its save failed or is late: the text of ARP's own answer, "Could not be saved" when ARP gave none, and the no-answer text when the save may have arrived. */
export function SaveFailed({ error, late, list }: { error: unknown; late: boolean; list: string }) {
  const failure = saveFailure(error);
  if (late || failure === "late") return <NoAnswer list={list} />;
  if (!error) return null;
  return <p className="error-text" role="alert">{failure === "none" ? COULD_NOT_SAVE : detailOf(error)}</p>;
}
