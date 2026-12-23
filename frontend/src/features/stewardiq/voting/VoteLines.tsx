import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { apiMessage } from "../../../lib/apiError";
import { votingApi, votingKeys, type Line } from "./api";
import { DataTable, OurVote } from "./DataTable";
import type { Filters } from "./filters";
import type { Widget } from "./layouts";
import { categoriesText, count, dayText, type NameOf } from "./names";
import { useDetails, useInFile } from "./openDetails";

/** The guideline that the published reason names, with the reason on hover; a file holds the reason itself. Without a published reason
 * the guideline that follows from the type of item, in italics. */
export function Reason({ line, names }: { line: Line; names: NameOf }) {
  const inFile = useInFile();
  if (line.rationale) {
    const named = line.guidelines.filter((g) => g.section).map((g) => names("guideline", g.id));
    return <span title={line.rationale}>{inFile || !named.length ? line.rationale : named.join(", ")}</span>;
  }
  const [derived] = line.guidelines;
  return derived ? <em title={`Derived from the type of item. Our guideline expects: ${derived.expects}`}>{names("guideline", derived.id)}</em> : <>–</>;
}

const COLUMNS = [
  { name: "Date", width: 11 }, { name: "Company", long: true, width: 19 }, { name: "Item", long: true, width: 24 }, { name: "Category", long: true, width: 18 }, { name: "Vote", width: 10 }, { name: "Reason", long: true, width: 18 },
];

/** The newest votes of the selection, one row per item. */
export function VoteLines({ widget, filters, names, againstOnly }: { widget: Widget; filters: Filters; names: NameOf; againstOnly: boolean }) {
  const open = useDetails();
  const limit = useInFile() ? 500 : 200;
  const asked = { ...filters, against_only: filters.against_only || againstOnly || undefined };
  const lines = useQuery({ queryKey: votingKeys.lines(asked, { limit }), queryFn: () => votingApi.lines(asked, { limit }), placeholderData: keepPreviousData });
  if (lines.isError) return <p className="error-text" role="alert">{apiMessage(lines.error)}</p>;
  if (!lines.data) return <p className="wg-note va-lines-wait loading" role="status">Loading votes…</p>;
  const { items, total } = lines.data;
  if (!items.length) return <p className="wg-note">No vote in this selection.</p>;
  const rows = items.map((line) => ({
    key: line.item_id, onOpen: () => open({ kind: "vote", line }),
    cells: [
      dayText(line), line.company, line.description || "–", categoriesText(line, names) || "–",
      <OurVote key="vote" line={line} names={names} />, <Reason key="reason" line={line} names={names} />,
    ],
  }));
  return (
    <>
      <DataTable label={widget.title} columns={COLUMNS} rows={rows} total={total} />
      <p className="wg-note" data-screen>{total > items.length ? `The newest ${count(items.length)} of ${count(total)} vote lines. “Vote lines” under Export holds all of them.` : `${count(total)} vote lines.`} A filled dot is a vote against management. The reason is the guideline that our published reason names; in italics it is derived from the type of item.</p>
    </>
  );
}
