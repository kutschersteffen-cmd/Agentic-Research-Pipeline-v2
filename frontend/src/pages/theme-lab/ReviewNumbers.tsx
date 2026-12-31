import { joinText, joined, leaveText, left } from "./reviewWords";
import type { ReviewView } from "./reviewApi";

const MAX_DOTS = 200;
const COLS = 20;
const PITCH = 12;

/** One dot per company, in one image with its text; above 200 only the number stands. */
function Dots({ n, label, tone }: { n: number; label: string; tone: "keep" | "go" | "out" }) {
  if (n < 1 || n > MAX_DOTS) return <p className="tl-dots" aria-hidden="true" />;
  const cols = Math.min(n, COLS);
  return (
    <svg className="tl-dots" data-tone={tone} role="img" viewBox={`0 0 ${cols * PITCH} ${Math.ceil(n / cols) * PITCH}`} width={cols * PITCH} height={Math.ceil(n / cols) * PITCH}>
      <title>{label}</title>
      {Array.from({ length: n }, (_, i) => <circle key={i} cx={(i % cols) * PITCH + PITCH / 2} cy={Math.floor(i / cols) * PITCH + PITCH / 2} r={4} />)}
    </svg>
  );
}

/** What changes in the list: the members before, the ones that join, the ones that leave, and the members now. */
export function ReviewNumbers({ summary }: { summary: ReviewView["summary"] }) {
  const [more, fewer] = [joined(summary), left(summary)];
  const cells: [string, string, number, "keep" | "go" | "out"][] = [
    [String(summary.before), "Members of the last list", summary.before, "keep"], [joinText(more), "Companies that join", more, "go"],
    [leaveText(fewer), "Companies that leave", fewer, "out"], [String(summary.after), "Members of the list now", summary.after, "keep"],
  ];
  return (
    <div className="tl-numbers" role="group" aria-label="What changes in the list">
      {cells.map(([text, label, n, tone]) => <div key={label}><b>{text}</b><span>{label}</span><Dots n={n} label={`${n} ${n === 1 ? "company" : "companies"}`} tone={tone} /></div>)}
    </div>
  );
}
