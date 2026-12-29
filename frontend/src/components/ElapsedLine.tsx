import { elapsedLabel, secondsSince } from "../lib/progress";
import { useElapsed } from "../lib/useElapsed";

/** The status line of a slow action, counting up while it is mounted. `text` builds the whole sentence for a
 * number of seconds. The counter is hidden from screen readers: a live region re-reads its whole text on every
 * change, so a visible counter inside it would be read out once a second. */
export function ElapsedLine({ text }: { text: (seconds: number) => string }) {
  const seconds = useElapsed(true);
  const counter = `${elapsedLabel(seconds)} elapsed. `;
  const [before, after] = text(seconds).split(counter);
  return (
    <p className="muted" role="status">
      {before}
      <span aria-hidden="true">{counter}</span>
      {after}
    </p>
  );
}

/** What ARP does right now, in words, with the loading wheel. The time counts from `since`, else from when the line appears, and
 * shows after `SHOW_TIME_AFTER` seconds, so a quick answer never flickers. Hidden from screen readers for the reason above. */
export function WorkingLine({ children, since, className = "muted" }: { children: string; since?: string; className?: string }) {
  const mounted = useElapsed(true);
  const seconds = since ? secondsSince(since) : mounted;
  return (
    <p className={`${className} loading`} role="status">
      {children}
      {seconds >= SHOW_TIME_AFTER && <span aria-hidden="true">, {elapsedLabel(seconds)}</span>}
    </p>
  );
}

const SHOW_TIME_AFTER = 5;
