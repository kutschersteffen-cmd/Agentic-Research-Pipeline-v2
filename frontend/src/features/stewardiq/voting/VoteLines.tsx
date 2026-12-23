import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { votingApi, votingKeys, type Line } from "./api";
import { DataTable, VoteDot } from "./DataTable";
import type { Filters } from "./filters";
import type { Widget } from "./layouts";
import { count, dateText, type NameOf } from "./names";

const LINES = 200;

/** The published reason as it stands; without one the guideline that follows from the type of item, in italics. */
function Reason({ line, names }: { line: Line; names: NameOf }) {
  if (line.rationale) return <span title={line.rationale}>{line.rationale}</span>;
  const [derived] = line.guidelines;
  return derived ? <em title={`Derived from the type of item. Our guideline expects: ${derived.expects}`}>{names("guideline", derived.id)}</em> : <>–</>;
}

const COLUMNS = [
  { name: "Date", width: 11 }, { name: "Company", long: true, width: 19 }, { name: "Item", long: true, width: 24 }, { name: "Category", long: true, width: 18 }, { name: "Vote", width: 10 }, { name: "Reason", long: true, width: 18 },
];

/** The newest votes of the selection, one row per item. */
export function VoteLines({ widget, filters, names, againstOnly }: { widget: Widget; filters: Filters; names: NameOf; againstOnly: boolean }) {
  const asked = { ...filters, against_only: filters.against_only || againstOnly || undefined };
  const lines = useQuery({ queryKey: votingKeys.lines(asked, { limit: LINES }), queryFn: () => votingApi.lines(asked, { limit: LINES }), placeholderData: keepPreviousData });
  if (lines.isError) return <p className="error-text" role="alert">{(lines.error as Error).message}</p>;
  if (!lines.data) return <p className="wg-note va-lines-wait" role="status">Loading votes…</p>;
  const { items, total } = lines.data;
  if (!items.length) return <p className="wg-note">No vote in this selection.</p>;
  const rows = items.map((line) => ({
    key: line.item_id,
    cells: [
      line.meeting_date ? dateText(line.meeting_date) : "–", line.company, line.description || "–", line.categories.map((c) => names("category", c)).join(", ") || "–",
      <span key="vote"><VoteDot against={line.against_management} name={line.against_management ? "Against management" : undefined} />{line.vote ? names("vote", line.vote) : "–"}</span>, <Reason key="reason" line={line} names={names} />,
    ],
  }));
  return (
    <>
      <DataTable label={widget.title} columns={COLUMNS} rows={rows} />
      <p className="wg-note">{total > items.length ? `The newest ${count(items.length)} of ${count(total)} vote lines. The CSV file under Export holds all of them.` : `${count(total)} vote lines.`} A filled dot is a vote against management. A reason in italics is derived from the type of item, all others are published.</p>
    </>
  );
}

export function LinesSwitch({ againstOnly, onChange }: { againstOnly: boolean; onChange: (againstOnly: boolean) => void }) {
  return (
    <span className="wg-switch" role="group" aria-label="Votes shown">
      <button type="button" aria-pressed={!againstOnly} onClick={() => onChange(false)}>All votes</button>
      <button type="button" aria-pressed={againstOnly} onClick={() => onChange(true)}>Against management</button>
    </span>
  );
}
