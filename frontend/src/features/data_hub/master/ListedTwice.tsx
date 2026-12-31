import { useContext, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Question } from "../../../components/ui/Modal";
import { PanelHideContext } from "../../../lib/contextPanel";
import { useListSearch } from "../../../lib/useListSearch";
import { FigureTable, type Column } from "../portfolios/FigureTable";
import { followAdvice, readAgain, twiceQuery, type TwinGroup } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { Failure, NotRead, plural } from "./Shared";
import { TwinsPanel } from "./TwinsPanel";
import { afterwards } from "../../../lib/storing";

type Row = TwinGroup & { key: string; label: string };
const each = (group: TwinGroup, what: "country" | "sector") => [...new Set(group.entries.map((e) => e[what] ?? "not known"))].join(" / ");
const COLUMNS: Column<Row>[] = [
  { label: "Entries", figure: true, text: (g) => String(g.entries.length) },
  { label: "Country", text: (g) => each(g, "country") },
  { label: "Sector", text: (g) => each(g, "sector") },
  { label: "ARP suggests", text: (g) => g.advice },
];
const inWords = (merge: number, apart: number) => [merge > 0 && `merge ${plural(merge, "name")}`, apart > 0 && `keep ${plural(apart, "name")} apart`].filter(Boolean).join(" and ");

/** Companies of one name: a person merges each group or keeps it apart, or follows ARP for all of them. */
export function ListedTwice({ onDone }: { onDone: Done }) {
  const query = useQuery(twiceQuery);
  const [open, setOpen] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const hidePanel = useContext(PanelHideContext);
  const queryClient = useQueryClient();
  const follow = useMutation({
    mutationFn: followAdvice,
    onSuccess: ({ merged, kept_apart }) => { onDone(`${plural(merged, "name")} merged, ${kept_apart} kept apart. Each can be undone under Changes.`, []); },
    onSettled: (_, error) => { setAsking(false); return afterwards(error, readAgain(queryClient)); },
  });
  const rows = (query.data?.groups ?? []).map((g) => ({ ...g, key: g.entries.map((e) => e.company_id).sort().join(), label: g.name }));
  const { shown, search } = useListSearch(rows, (g) => `${g.name} ${g.entries.flatMap((e) => e.identifiers.map((i) => i.value)).join(" ")}`, "Search name or identifier");
  if (!query.data) return <NotRead query={query} what="the names" />;
  const chosen = rows.find((g) => g.key === open);
  const merge = rows.filter((g) => g.advice === "Merge").length;
  const failed = follow.data?.failed ?? [];
  return (
    <>
      {failed.length > 0 && <ul className="error-text" role="alert">{failed.map((f) => <li key={f.name}>{`${f.name} stays in the list: ${f.reason}`}</li>)}</ul>}
      <Failure error={follow.error} />
      {rows.length === 0 && <p>No company is listed twice.</p>}
      {rows.length > 0 && (
        <>
          <div className="pf-filters">
            <p className="muted">Two entries split a company: its holdings, votes and engagements each show only a part.</p>
            <button type="button" className="pf-end" onClick={() => setAsking(true)}>Follow ARP for all</button>
          </div>
          <div>{search}<FigureTable name="Name" rows={shown} columns={COLUMNS} onOpen={(g) => setOpen(g.key)} /></div>
        </>
      )}
      {chosen && (
        <TwinsPanel key={chosen.key} group={chosen} onDone={(text, changes) => { setOpen(null); onDone(text, changes); }} onClose={() => { setOpen(null); hidePanel(); }} />
      )}
      {asking && (
        <Question title="Follow ARP for all?" onNo={() => setAsking(false)} foot={(
          <>
            <button type="button" className="secondary" disabled={follow.isPending} onClick={() => setAsking(false)}>Cancel</button>
            <button type="button" disabled={follow.isPending} aria-busy={follow.isPending} onClick={() => follow.mutate()}>Follow ARP</button>
          </>
        )}>
          <p>{`ARP will ${inWords(merge, rows.length - merge)}. Each can be undone on its own.`}</p>
        </Question>
      )}
    </>
  );
}
