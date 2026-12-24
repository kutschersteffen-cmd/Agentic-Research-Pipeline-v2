import { STATE_WORDS, type State } from "./voice";

/** Yes, no or no data: three shapes, so that they read without colour. */
export function Mark({ state, of }: { state: State; of?: string }) {
  return <i className="vo-mark" data-state={state} role="img" aria-label={of ? `${of}: ${STATE_WORDS[state]}` : STATE_WORDS[state]} />;
}
