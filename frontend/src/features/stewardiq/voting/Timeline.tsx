import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ChartPlace } from "../../../components/charts/widget/WidgetChart";
import { cut, textWidth, wrapped } from "../../../components/charts/widget/text";
import { activatable } from "../../../lib/activatable";
import type { Line } from "./api";
import { againstAt, linksOf, reasonsOf, shownItems, type MeetingVotes, type Reason } from "./company";
import { DataTable, VoteDot } from "./DataTable";
import { useDetails, useInFile } from "./openDetails";
import type { Look } from "./look";
import { dateText, itemsText, voteText, type NameOf } from "./names";

/** Votes against, linked across meetings: one column per meeting, the newest on the right. A line joins an item we voted against with the
 * same item at the next meeting we voted against it, or, by reason, the meetings with votes against for the same reason. */

type Props = { title: string; meetings: MeetingVotes[]; names: NameOf; look: Look; table: boolean };

const numbered = (line: Line) => [line.item_number, line.issue].filter(Boolean).join("  ");

export function Timeline({ title, meetings, names, look, table }: Props) {
  const inFile = useInFile();
  if (table && inFile) return <VoteTable title={title} meetings={meetings} names={names} />;
  if (table) return <ItemTable title={title} meetings={meetings} names={names} />;
  if (look.as === "cards") return <Cards meetings={meetings} names={names} look={look} />;
  return look.timeline === "reason" ? <ByReason title={title} meetings={meetings} names={names} short={look.as === "lines"} /> : <ByItem title={title} meetings={meetings} names={names} look={look} />;
}

const COLUMN = 210;
/** Where the columns stand; many meetings make the drawing wider than its place, which then scrolls sideways and shows whole columns only.
 * A file cannot scroll: there the columns become as narrow as they can. */
function columnsIn(place: number, meetings: number, gap: number, inFile: boolean) {
  const inPlace = Math.min(meetings, Math.max(1, Math.floor((place + gap) / (COLUMN + gap))));
  const column = inFile && inPlace < meetings ? COLUMN : (place + gap) / inPlace - gap;
  return { width: meetings * (column + gap) - gap, column, x: (i: number) => i * (column + gap) };
}
type Columns = ReturnType<typeof columnsIn>;

/** Makes a group of marks a button. */
const opens = (go: () => void) => ({ role: "button", ...activatable(go) });

/** A place that scrolls sideways and opens at the newest meeting. */
function usePlaceAtNewest(meetings: MeetingVotes[]) {
  const place = useRef<HTMLDivElement>(null);
  const newest = meetings.at(-1)!.id;
  useEffect(() => { if (place.current) place.current.scrollLeft = place.current.scrollWidth; }, [newest]);
  return place;
}

const HEAD = 72;
/** The line of time with a dot, the date and the result of each meeting. */
function Dates({ meetings, at, gap }: { meetings: MeetingVotes[]; at: Columns; gap: number }) {
  const open = useDetails();
  return (
    <svg width={at.width} height={HEAD} viewBox={`0 0 ${at.width} ${HEAD}`} role="group" aria-label="Meetings">
      {meetings.map((m, i) => (
        <g key={m.id}>
          {i < meetings.length - 1 && <line className="va-time" x1={at.x(i) + 6} x2={at.x(i) + at.column + gap + 6} y1={12} y2={12} />}
          <circle cx={at.x(i) + 6} cy={12} r={6} fill="var(--c0)" />
          <g {...opens(() => open({ kind: "meeting", id: m.id }))} aria-label={`Meeting of ${dateText(m.date)}, ${m.against} of ${m.lines.length} against`}>
            <rect className="wg-hit" x={at.x(i) - 4} y={24} width={at.column} height={44} />
            <text className="wg-value va-date" x={at.x(i)} y={40}>{dateText(m.date)}</text>
            <text x={at.x(i)} y={60}>{`${m.against} of ${m.lines.length} against`}</text>
          </g>
        </g>
      ))}
    </svg>
  );
}

/** The scrolling place of a timeline. */
function Scroll({ title, meetings, gap, children }: { title: string; meetings: MeetingVotes[]; gap: number; children: (at: Columns) => ReactNode }) {
  const place = usePlaceAtNewest(meetings);
  const inFile = useInFile();
  return (
    <div className="va-timeline" ref={place} tabIndex={0} role="region" aria-label={`${title}, by meeting`}>
      <ChartPlace scrolls>
        {(width) => {
          const at = columnsIn(width, meetings.length, gap, inFile);
          return <><Dates meetings={meetings} at={at} gap={gap} /><div className="va-timeline-body" style={{ width: at.width }}>{children(at)}</div></>;
        }}
      </ChartPlace>
    </div>
  );
}

const GAP = 64;
const TITLE = 30;
const LINE = 17;
const MOST_LINES = 6;

type Placed = { line: Line; x: number; y: number; /** Where a line to the next meeting starts. */ end: number; head: string[]; text: string[]; /** The whole reason, "" where none is shown. */ reason: string; height: number };

/** Each meeting's items below each other in its column. */
const placeItems = (meetings: MeetingVotes[], shown: (m: MeetingVotes) => Line[], columns: Columns, reasonOf: (line: Line) => string): Placed[][] => meetings.map((m, i) => {
  let y = 0;
  return shown(m).map((line): Placed => {
    const reason = reasonOf(line);
    const text = reason ? wrapped(reason, columns.column - 26, MOST_LINES) : [];
    const head = wrapped(numbered(line), columns.column - 34, 3);
    const x = columns.x(i);
    const here = { line, x, y, head, text, reason, end: x + 26 + textWidth(head[0]) * 1.04, height: TITLE + (head.length + text.length - 1) * LINE + (text.length ? 8 : 0) };
    y += here.height;
    return here;
  });
});

function ByItem({ title, meetings, names, look }: Omit<Props, "table">) {
  const [near, setNear] = useState<string | null>(null);
  const open = useDetails();
  const at = useMemo(() => againstAt(meetings), [meetings]);
  const repeated = (line: Line) => line.against_management && at.get(line.issue)!.length > 1;
  const shown = useMemo(() => shownItems(meetings, look.timeline), [meetings, look.timeline]);
  const years = (line: Line) => at.get(line.issue)!.map((m) => m.date.slice(0, 4)).join(", ");
  const linked = [...at.values()].some((m) => m.length > 1);
  // Measuring the text takes long, and pointing at an item draws the timeline again.
  const placedAt = useMemo(() => {
    const known = new Map<number, Placed[][]>();
    const reasonOf = (line: Line) => (look.as === "reasons" && line.against_management ? reasonText(line, names) : "");
    return (columns: Columns) => {
      const placed = known.get(columns.width) ?? placeItems(meetings, shown, columns, reasonOf);
      known.set(columns.width, placed);
      return placed;
    };
  }, [meetings, shown, look.as, names]);
  return (
    <>
      <Scroll title={title} meetings={meetings} gap={GAP}>
        {(columns) => {
          const placed = placedAt(columns);
          const height = Math.max(TITLE, ...placed.map((column) => column.reduce((sum, p) => sum + p.height, 0)));
          return (
            <svg width={columns.width} height={height} viewBox={`0 0 ${columns.width} ${height}`} role="group" aria-label={title} data-near={near !== null || undefined}>
              {linksOf(placed).map(({ from, to }) => {
                const [x1, x2, bend] = [from.x + columns.column, to.x - 2, GAP / 2];
                const [y1, y2] = [from.y + TITLE / 2 + 4, to.y + TITLE / 2 + 4];
                return <path key={`${from.line.item_id} ${to.line.item_id}`} className="va-link-line" data-on={near === from.line.issue || undefined} d={`M${Math.min(from.end, x1)} ${y1}H${x1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`} />;
              })}
              {placed.flat().map(({ line, x, y, head, text, reason, height: tall }) => {
                const back = repeated(line);
                const vote = voteText(line, names);
                const tip = [[line.item_number, line.description].filter(Boolean).join(" "), vote, reason, back && `Against in ${years(line)}`].filter(Boolean).join("\n");
                return (
                  <g key={line.item_id} className="va-item" data-on={near === line.issue || undefined} aria-label={tip.replaceAll("\n", ". ")} {...opens(() => open({ kind: "vote", line }))}
                    onPointerEnter={() => setNear(back ? line.issue : null)} onPointerLeave={() => setNear(null)} onFocus={() => setNear(back ? line.issue : null)} onBlur={() => setNear(null)}>
                    <rect className="wg-hit" x={x - 4} y={y} width={columns.column + 8} height={tall} data-tip={tip} />
                    <circle className="va-year" cx={x + 6} cy={y + TITLE / 2 + 4} r={5} data-against={line.against_management || undefined} />
                    {head.map((t, n) => <text key={n} className={back ? "wg-value va-over" : "va-over"} x={x + 20} y={y + TITLE / 2 + 9 + n * LINE}>{t}</text>)}
                    {text.map((t, n) => <text key={n} className="va-why va-over" data-derived={!line.rationale || undefined} x={x + 20} y={y + TITLE + 9 + (head.length - 1 + n) * LINE}>{t}</text>)}
                  </g>
                );
              })}
            </svg>
          );
        }}
      </Scroll>
      {!linked && <p className="wg-note">No item was voted against at two meetings, so there is no line.</p>}
      {look.as === "reasons" && <ReasonNote />}
    </>
  );
}

/** The published reason as it stands; without one the guideline that follows from the type of item. */
const reasonText = (line: Line, names: NameOf) => line.rationale ?? line.guidelines.map((g) => names("guideline", g.id)).join(", ");
export const ReasonNote = () => <p className="wg-note" data-screen>A reason in italics is derived from the type of item, all others are published. Click an item to read it in full, with what our guideline expects.</p>;

const REASON_GAP = 56;

/** One box per guideline and meeting. `short`: only the name and the number of items. */
function ByReason({ title, meetings, names, short }: Pick<Props, "title" | "meetings" | "names"> & { short: boolean }) {
  const open = useDetails();
  const reasons = useMemo(() => reasonsOf(meetings), [meetings]);
  if (!reasons.length) return <p className="wg-note">{meetings.some((m) => m.against) ? "The filing names no reason for these votes." : "No vote against management."}</p>;
  const box = short ? 56 : 112;
  const row = box + 16;
  return (
    <>
      <Scroll title={title} meetings={meetings} gap={REASON_GAP}>
        {(at) => (
          <svg width={at.width} height={reasons.length * row} viewBox={`0 0 ${at.width} ${reasons.length * row}`} role="group" aria-label={title}>
            {reasons.map((reason, r) => {
              const y = r * row + 1;
              const own = meetings.flatMap((m, i) => (reason.at.has(m.id) ? [i] : []));
              return (
                <g key={reason.id}>
                  {own.slice(1).map((to, n) => <path key={to} className="va-link-line" d={`M${at.x(own[n]) + at.column} ${y + box / 2}H${at.x(to)}`} />)}
                  {own.map((i) => <ReasonBox key={i} reason={reason} lines={reason.at.get(meetings[i].id)!} names={names} x={at.x(i)} y={y} width={at.column} height={box} short={short} onOpen={() => open({ kind: "reason", guideline: reason.id, meeting: meetings[i].id })} />)}
                </g>
              );
            })}
          </svg>
        )}
      </Scroll>
      <p className="wg-note">A line joins the meetings with votes against for the same reason. A name in italics is derived from the type of item, all others are named in the published reason.</p>
    </>
  );
}

function ReasonBox({ reason, lines, names, x, y, width, height, short, onOpen }: { reason: Reason; lines: Line[]; names: NameOf; x: number; y: number; width: number; height: number; short: boolean; onOpen: () => void }) {
  const name = names("guideline", reason.id);
  const many = itemsText(lines.length);
  const numbers = lines.map((l) => l.item_number).filter(Boolean).join(", ");
  return (
    <g {...opens(onOpen)} aria-label={`${name}, ${many}`}>
      <rect className="va-box" x={x} y={y} width={width} height={height} rx={6} data-tip={[name, reason.expects, many].join("\n")} />
      <circle className="va-year" data-against cx={x + 17} cy={y + 19} r={5} />
      <text className="wg-value" data-derived={reason.derived || undefined} x={x + 30} y={y + 24}>{cut(name, width - 42)}</text>
      {!short && wrapped(reason.expects, width - 28, 3).map((t, n) => <text key={n} className="va-why" x={x + 14} y={y + 46 + n * LINE}>{t}</text>)}
      <text x={x + 14} y={y + height - 12}>{cut(numbers ? `${many}: ${numbers}` : many, width - 28)}</text>
    </g>
  );
}

function Cards({ meetings, names, look }: Pick<Props, "meetings" | "names" | "look">) {
  const open = useDetails();
  const at = useMemo(() => againstAt(meetings), [meetings]);
  const shown = useMemo(() => shownItems(meetings, look.timeline), [meetings, look.timeline]);
  const place = usePlaceAtNewest(meetings);
  return (
    <>
      <div className="va-cards" ref={place} style={{ gridTemplateColumns: `repeat(${meetings.length}, minmax(240px, 1fr))` }}>
        {meetings.map((m) => (
          <section key={m.id} aria-label={`Meeting of ${dateText(m.date)}`}>
            <button type="button" className="va-link" onClick={() => open({ kind: "meeting", id: m.id })}>{dateText(m.date)}</button>
            <p>{`${m.against} of ${m.lines.length} against`}</p>
            <div className="va-cards-list">
              {shown(m).map((line) => {
                const times = line.against_management ? at.get(line.issue)!.length : 0;
                return (
                  <button key={line.item_id} type="button" className="va-card" onClick={() => open({ kind: "vote", line })}>
                    <b>{numbered(line)}</b>
                    <small><VoteDot against={line.against_management} />{[voteText(line, names), names("category", line.categories[0] ?? "Other"), times > 1 && `against ${times} times`].filter(Boolean).join(", ")}</small>
                    {line.against_management && <span data-derived={!line.rationale || undefined}>{reasonText(line, names)}</span>}
                  </button>
                );
              })}
              {!shown(m).length && <p className="wg-note">No item in this view.</p>}
            </div>
          </section>
        ))}
      </div>
      <ReasonNote />
    </>
  );
}

/** Every item we voted against, with the meetings, the reason and what we expect. */
function ItemTable({ title, meetings, names }: Pick<Props, "title" | "meetings" | "names">) {
  const open = useDetails();
  const at = againstAt(meetings);
  if (!at.size) return <p className="wg-note">No vote against management.</p>;
  const years = [...new Set(meetings.map((m) => m.date.slice(0, 4)))];
  const columns = [{ name: "Item", long: true }, ...years.map((name) => ({ name, number: true })), { name: "Guideline" }, { name: "Published reason", long: true }, { name: "Our guideline expects", long: true }];
  const rows = [...at].sort((a, b) => b[1].length - a[1].length).map(([issue, own]) => {
    const line = own.at(-1)!.lines.find((l) => l.against_management && l.issue === issue)!; // the newest one
    return {
      key: issue, onOpen: () => open({ kind: "vote", line }),
      cells: [
        issue, ...years.map((y) => (own.some((m) => m.date.startsWith(y)) ? <VoteDot key={y} against name="Against" /> : "–")),
        <Guidelines key="guideline" line={line} names={names} />, line.rationale ?? "–", line.guidelines.map((g) => g.expects).join(" ") || "–",
      ],
    };
  });
  return <><DataTable label={title} columns={columns} rows={rows} /><p className="wg-note">A dot is a year in which we voted against the item. Reason and guideline are those of the newest vote against it.</p></>;
}

/** In italics when they follow from the type of item. */
function Guidelines({ line, names }: { line: Line; names: NameOf }) {
  const text = line.guidelines.map((g) => names("guideline", g.id)).join(", ") || "–";
  return line.guidelines.some((g) => !g.section) ? <em>{text}</em> : <>{text}</>;
}

/** For a file: every vote against management in a row of its own, the newest meeting first. */
function VoteTable({ title, meetings, names }: Pick<Props, "title" | "meetings" | "names">) {
  const columns = ["Date", "Item no.", "Item", "Our vote", "Guideline", "Published reason", "Our guideline expects"].map((name) => ({ name }));
  const against = [...meetings].reverse().flatMap((m) => m.lines.filter((l) => l.against_management).map((line) => ({ date: m.date, line })));
  if (!against.length) return <p className="wg-note">No vote against management.</p>;
  const rows = against.map(({ date, line }) => ({
    key: line.item_id,
    cells: [
      dateText(date), line.item_number ?? "–", line.description || line.issue, line.vote ? names("vote", line.vote) : "–",
      <Guidelines key="guideline" line={line} names={names} />, line.rationale ?? "–", line.guidelines.map((g) => g.expects).join(" ") || "–",
    ],
  }));
  return <DataTable label={title} columns={columns} rows={rows} />;
}
