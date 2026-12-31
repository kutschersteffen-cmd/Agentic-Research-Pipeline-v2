import { useInfiniteQuery } from "@tanstack/react-query";
import { WorkButton } from "../../../components/WorkButton";
import { when } from "../../../lib/runs";
import { useListSearch } from "../../../lib/useListSearch";
import { dayText } from "../release/format";
import { NotRead } from "../release/parts";
import { loadsQuery, type FeedName, type Load } from "./api";
import { hasPage, loadHref, LOAD_STATUS } from "./hubText";

/** The loads of one feed, or of all, newest first, in a window of its own. */
export function Loads({ feed }: { feed?: FeedName }) {
  const read = useInfiniteQuery(loadsQuery(feed));
  const rows = read.data?.pages.flat() ?? [];
  const { shown, search } = useListSearch(rows, (l) => `${l.name} ${l.file_name ?? ""} ${LOAD_STATUS[l.status]} ${l.loaded_by ?? ""} ${dayText(l.as_of)}`, "Search loads");
  if (!read.data) return <NotRead read={read} failed="ARP could not read the loads. What is in use has not changed." />;
  if (rows.length === 0) return <p className="muted">Nothing was loaded yet.</p>;
  return (
    <>
      {search}
      <div className="scroll-box dh-points-box" role="region" aria-label="Loads" tabIndex={0}>
        <table className="co-table dh-table">
          <caption className="visually-hidden">Loads</caption>
          <thead><tr><th scope="col">What</th><th scope="col">When</th><th scope="col">Data as of</th><th scope="col" className="r">Rows</th><th scope="col">Status</th><th scope="col">By</th></tr></thead>
          <tbody>{shown.map((l) => <Row key={l.load_id} load={l} />)}</tbody>
        </table>
      </div>
      {read.isFetchNextPageError && <p className="error-text" role="alert">ARP could not read the older loads.</p>}
      {read.hasNextPage && <WorkButton className="secondary dr-more" onClick={() => read.fetchNextPage()}>Show older loads</WorkButton>}
    </>
  );
}

function Row({ load }: { load: Load }) {
  const page = hasPage(load);
  const name = load.name || load.file_name || "File";
  return (
    <tr data-still={page ? undefined : ""} onClick={page ? (e) => { if (!(e.target as HTMLElement).closest("a")) window.location.hash = loadHref(load); } : undefined}>
      <td>{page ? <a href={loadHref(load)}>{name}</a> : name}{load.file_name && load.file_name !== name && <small>{load.file_name}</small>}</td>
      <td data-head="When">{when(load.loaded_at)}</td>
      <td data-head="Data as of">{load.as_of ? dayText(load.as_of) : "–"}</td>
      <td className="r" data-head="Rows">{load.rows ? load.rows.toLocaleString("en") : "–"}</td>
      <td data-head="Status"><LoadStatus load={load} />{load.detail && <small>{load.detail}</small>}</td>
      <td data-head="By">{load.loaded_by ?? "–"}</td>
    </tr>
  );
}

const TONE: Partial<Record<Load["status"], string>> = { waiting: "run", rejected: "error" };
export const LoadStatus = ({ load }: { load: Pick<Load, "status"> }) => <span className="dh-status" data-tone={TONE[load.status]}>{LOAD_STATUS[load.status]}</span>;
