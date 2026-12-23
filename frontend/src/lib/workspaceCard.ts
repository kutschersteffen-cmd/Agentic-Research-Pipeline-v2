export const DONE = new Set(["completed", "partially_completed"]);

type Waiting = { review: number; decisions: number; ballots: number; total: number };
const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const sane = (w: Waiting) =>
  [w.review, w.decisions, w.ballots, w.total].every((n) => Number.isInteger(n) && n >= 0) && w.total === w.review + w.decisions + w.ballots;

/** The Review Queue's note on what waits elsewhere: stewardship decisions and ballots. */
export const alsoWaiting = (w: Waiting): { text: string; href: string }[] =>
  sane(w)
    ? [
        { n: w.decisions, one: "stewardship decision", many: "stewardship decisions", place: "Review Queue", href: "#/stewardship/review" },
        { n: w.ballots, one: "ballot", many: "ballots", place: "Proxy Desk", href: "#/proxybeacon" },
      ]
        .filter((p) => p.n > 0)
        .map((p) => ({ text: `${counted(p.n, p.one, p.many)} also ${p.n === 1 ? "waits" : "wait"}, in ${p.place} →`, href: p.href }))
    : [];
