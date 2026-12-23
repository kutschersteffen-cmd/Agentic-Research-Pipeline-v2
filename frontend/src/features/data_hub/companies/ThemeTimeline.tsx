import { dayMonth } from "../../../lib/issuer360";
import { useChartWidth } from "../../../lib/useChartWidth";
import { contactPath, isTalk, kindText, ownMeetings, since2024, titleOf, today, votesText, type Contact } from "./stewardshipPage";
import type { Meeting } from "./companyStewardship";

const LANE = 62; // px per line: the theme's name above, the points, the steps below
const POINTS_AT = 32;
const EDGE = 8;
const CHAR = 6.8; // px, a wide average at 13px: a label is rather cut too early than drawn over the next one

const time = (iso: string) => Date.parse(iso.slice(0, 10));
const fit = (text: string, width: number) => (text.length * CHAR <= width ? text : `${text.slice(0, Math.max(1, Math.floor(width / CHAR) - 1))}…`);

type Label = { x: number; text: string };
/** The labels under the points, newest first: one that would touch the label to its right is left out (the tooltip has it). */
function withoutOverlap(labels: Label[], width: number): Label[] {
  let free = width;
  return [...labels].sort((a, b) => b.x - a.x).flatMap(({ x, text }) => {
    const left = Math.min(x - 6, width - text.length * CHAR);
    if (left + text.length * CHAR > free) return [];
    free = left - 8;
    return [{ x: left, text }];
  });
}

type Props = { companyRef: string; contacts: Contact[]; meetings: Meeting[]; colorOf: (theme: string) => string };

/** `Since 2024`: one line per theme with a point for each contact, the last line our votes. */
export function ThemeTimeline({ companyRef, contacts, meetings, colorOf }: Props) {
  const [ref, width] = useChartWidth(1200);
  const dated = contacts.filter((c) => since2024(c.date));
  const votes = ownMeetings(meetings).filter((m) => since2024(m.meeting_date));
  if (!dated.length && !votes.length) return null;

  const themes = [...new Set(dated.map((c) => c.theme))];
  const height = (themes.length + (votes.length ? 1 : 0)) * LANE;
  const start = Date.UTC(2024, 0, 1);
  const end = Math.max(time(today()), ...dated.map((c) => time(c.date!))) + 60 * 86_400_000;
  const x = (iso: string) => EDGE + ((time(iso) - start) / (end - start)) * (width - 2 * EDGE);
  const years = Array.from({ length: new Date(end).getUTCFullYear() - 2023 }, (_, i) => 2024 + i);
  const name = (text: string, first: number, y: number) => {
    const shown = fit(text, width - 4);
    return <text className="st-theme" x={Math.max(0, Math.min(first - 6, width - shown.length * CHAR))} y={y - 14}>{shown}<title>{text}</title></text>;
  };
  const under = (labels: Label[], y: number) => withoutOverlap(labels, width).map((l) => <text key={l.x} x={l.x} y={y + 22}>{l.text}</text>);
  const voteLine = themes.length * LANE + POINTS_AT;
  return (
    <section className="wb-section">
      <h2>Since 2024</h2>
      <div ref={ref} className="st-timeline">
        <svg viewBox={`0 0 ${width} ${height + 20}`} width={width} height={height + 20} role="group" aria-label="Contacts by theme and votes since 2024">
          {years.map((year) => {
            const at = x(`${year}-01-01`);
            return <g key={year}><line className="st-year" x1={at} x2={at} y1={0} y2={height} />{at < width - 34 && <text className="st-axis" x={at + 6} y={height + 14}>{year}</text>}</g>;
          })}
          {themes.map((theme, lane) => {
            const y = lane * LANE + POINTS_AT;
            const own = dated.filter((c) => c.theme === theme); // newest first
            const [first, last] = [x(own[own.length - 1].date!), x(own[0].date!)];
            const color = colorOf(theme);
            return (
              <g key={theme}>
                {name(theme, first, y)}
                <line x1={first} x2={last} y1={y} y2={y} stroke={color} strokeWidth={2} opacity={0.45} />
                {own.map((c) => (
                  <a key={c.contact_id} href={contactPath(companyRef, c.contact_id)} aria-label={`${theme}: ${titleOf(c)}, ${dayMonth(c.date)}`}>
                    <title>{[theme, `${dayMonth(c.date)}, ${kindText(c).toLowerCase()}`, titleOf(c), c.step_after].filter(Boolean).join("\n")}</title>
                    <circle cx={x(c.date!)} cy={y} r={12} fill="transparent" />
                    <circle className="st-point" cx={x(c.date!)} cy={y} r={5.5} fill={isTalk(c) ? color : "var(--arp-ground)"} stroke={color} />
                  </a>
                ))}
                {under(own.flatMap((c) => (c.step_after ? [{ x: x(c.date!), text: c.step_after }] : [])), y)}
              </g>
            );
          })}
          {votes.length > 0 && (
            <g>
              {name("Our votes", x(votes[votes.length - 1].meeting_date!), voteLine)}
              {votes.map((m) => (
                <rect key={m.meeting_id} className="st-vote" x={x(m.meeting_date!) - 6} y={voteLine - 6} width={12} height={12} rx={2} data-against={m.items.some((i) => i.against_management) || undefined}>
                  <title>{`${dayMonth(m.meeting_date)}, shareholder meeting\n${votesText(m)}`}</title>
                </rect>
              ))}
              {under(votes.map((m) => ({ x: x(m.meeting_date!), text: votesText(m) })), voteLine)}
            </g>
          )}
        </svg>
      </div>
      {dated.length > 0 && <p className="st-legend"><span><i className="st-mark" data-filled />Call or meeting</span><span><i className="st-mark" />Letter, e-mail or other</span>{votes.length > 0 && <span><i className="st-mark" data-square />Vote</span>}</p>}
    </section>
  );
}
