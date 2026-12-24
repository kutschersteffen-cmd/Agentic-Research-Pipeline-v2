import { useEffect, useState } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { FilterButton } from "../../../components/workbench/FilterButton";
import { useDebounced } from "../../../lib/useDebounced";
import { useNearEnd } from "../../../lib/useNearEnd";
import { searchLibrary, type Answer, type Kind } from "./api";
import { counted } from "./format";
import { DocumentTable, ListTable, Passages, ResultTable, ValueTable } from "./LibraryTables";
import "./library.css";
import { Icon } from "../../../components/Icon";

const SEARCH_DELAY_MS = 300;
const KINDS: [Kind, string][] = [["documents", "Documents"], ["values", "Values"], ["results", "Results"], ["lists", "Lists"]];
const STATUSES: Record<Kind, string[]> = {
  documents: ["Hidden"],
  values: ["Checked by a person", "Taken over by ARP", "To review"],
  results: ["Running", "Values to review", "Finished", "Stopped early", "Never finished"],
  lists: [],
};

function Rows({ kind, answer }: { kind: Kind; answer: Answer }) {
  if (kind === "documents") return <DocumentTable rows={answer.documents.rows} />;
  if (kind === "values") return <ValueTable rows={answer.values.rows} />;
  if (kind === "results") return <ResultTable rows={answer.results.rows} />;
  return <ListTable rows={answer.lists.rows} />;
}

/** All pages of one kind read so far as one answer. */
function joined(pages: Answer[], kind: Kind): Answer {
  const rows = pages.flatMap((p) => p[kind].rows as unknown[]);
  return { ...pages[0], [kind]: { ...pages[pages.length - 1][kind], rows } } as Answer;
}

/** `#/library` (spec data-hub, decision 33): one search over documents, values, results and lists, open below each other in one window that
 * scrolls; a kind alone (`?kind=`) loads on as it is scrolled. */
export function LibraryPage() {
  const [params, setParams] = useSearchParams();
  const kind = KINDS.find(([id]) => id === params.get("kind"))?.[0] ?? null;
  const status = params.get("status");
  const asked = params.get("q") ?? "";
  const [typed, setTyped] = useState(asked);
  const late = useDebounced(typed.trim(), SEARCH_DELAY_MS);
  const change = (next: Record<string, string | null>, replace = false) => setParams((p) => {
    const out = new URLSearchParams(p);
    for (const [key, value] of Object.entries(next)) if (value) out.set(key, value); else out.delete(key);
    return out;
  }, { replace });
  // The address holds the search, so a reload and Back keep it.
  useEffect(() => { if (late !== asked) change({ q: late }, true); }, [late]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (asked !== typed.trim()) setTyped(asked); }, [asked]); // eslint-disable-line react-hooks/exhaustive-deps

  const all = useQuery({
    queryKey: ["library", asked], enabled: kind === null, placeholderData: keepPreviousData,
    queryFn: ({ signal }) => searchLibrary({ q: asked }, signal),
  });
  const one = useInfiniteQuery({
    queryKey: ["library", asked, kind, status], enabled: kind !== null, placeholderData: keepPreviousData,
    queryFn: ({ pageParam, signal }) => searchLibrary({ q: asked, kind: kind!, status: status ?? undefined, offset: pageParam }, signal),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p[kind!].rows.length, 0);
      return loaded < last[kind!].total && last[kind!].rows.length > 0 ? loaded : undefined;
    },
  });
  const read = kind ? one : all;
  const answer = kind ? one.data && joined(one.data.pages, kind) : all.data;
  const end = useNearEnd(() => void one.fetchNextPage(), kind !== null && one.hasNextPage && !one.isFetchingNextPage && !one.isFetchNextPageError);

  const shown = kind ? KINDS.filter(([id]) => id === kind) : KINDS;
  const passages = answer?.passages ?? [];
  const none = !!answer && !passages.length && shown.every(([id]) => answer[id].total === 0);
  const values = kind === "values" ? answer?.values.by_status : undefined;

  return (
    <div className="page wb-page lib-page">
      <header>
        <div className="page-bar"><h1>Data Library</h1></div>
        <div className="wb-toolbar">
          <input className="wb-search" type="search" aria-label="Search the Data Library" placeholder="Company, document, value or a sentence from a report" maxLength={200}
            aria-busy={read.isPlaceholderData} value={typed} onChange={(e) => setTyped(e.target.value)} />
          <fieldset className="seg co-scope lib-kinds">
            <legend className="visually-hidden">What to show</legend>
            {([[null, "All"], ...KINDS] as [Kind | null, string][]).map(([id, label]) => (
              <label key={label}>
                <input type="radio" name="library-kind" checked={kind === id} onChange={() => change({ kind: id, status: null })} />
                {label}{id && answer && !status ? ` ${answer[id].total.toLocaleString("en")}` : ""}
              </label>
            ))}
          </fieldset>
          {kind && STATUSES[kind].length > 0 && (
            <FilterButton groups={[{ name: "Status", options: STATUSES[kind].map((s) => ({ value: s, label: s })), value: status, onChange: (s) => change({ status: s }) }]} />
          )}
          <a className="button-link secondary lib-add" href="#/library/add"><Icon name="Add" />Add document</a>
        </div>
      </header>
      {values && (
        <p className="lib-counts">
          {Object.entries(values).map(([name, n]) => `${name}: ${n.toLocaleString("en")}`).join(" · ")}
        </p>
      )}
      {read.isError && (
        <p className="error-text" role="alert">
          The Data Library could not be read. Nothing in it changed. <button type="button" className="secondary" onClick={() => void (kind && one.isFetchNextPageError ? one.fetchNextPage() : read.refetch())}><Icon name="Refresh" />Try again</button>
        </p>
      )}
      {read.isPending && !read.isError && <p className="muted loading" role="status">Loading…</p>}
      {none && (asked || status ? <NothingFound q={asked} status={status} onClear={() => { setTyped(""); change({ q: null, status: null }); }} /> : (
        <section className="lib-none">
          <h2>Nothing here yet</h2>
          <p className="muted">{kind && kind !== "documents" ? "It fills with the first extraction." : "Documents come from extractions, from Agent ARP or from you."}</p>
        </section>
      ))}
      {answer && !none && (
        <div className={`scroll-box scroll-page scroll-groups${values ? " lib-below-counts" : ""}`} role="region" aria-label="Data Library" tabIndex={0}>
          {passages.length > 0 && (
            <section>
              <h2>Passages</h2>
              <Passages rows={passages} q={asked} />
            </section>
          )}
          {shown.filter(([id]) => answer[id].total > 0).map(([id, label]) => (
            <section key={id}>
              <h2>
                {kind ? counted[id](answer[id].total) : label}
                {!kind && answer[id].total > answer[id].rows.length && (
                  <button type="button" className="link-button" onClick={() => change({ kind: id })}>All {counted[id](answer[id].total)}</button>
                )}
              </h2>
              <Rows kind={id} answer={answer} />
            </section>
          ))}
          <div ref={end} aria-hidden="true" />
        </div>
      )}
      {one.isFetchingNextPage && <p className="muted loading" role="status">Loading more…</p>}
    </div>
  );
}

/** No hit: how much was searched, so the person can tell an empty library from a word that is not there. */
function NothingFound({ q, status, onClear }: { q: string; status: string | null; onClear: () => void }) {
  const whole = useQuery({ queryKey: ["library", ""], queryFn: ({ signal }) => searchLibrary({ q: "" }, signal) });
  const n = whole.data;
  return (
    <section className="lib-none" role="status">
      <h2>Nothing found</h2>
      <p className="muted">
        {n && `Searched ${counted.documents(n.documents.total)}, ${counted.values(n.values.total)}, ${counted.results(n.results.total)} and ${counted.lists(n.lists.total)}`}
        {n && (q ? ` for “${q}”.` : ` with the status ${status}.`)}
      </p>
      <p><button type="button" className="secondary" onClick={onClear}>Clear search</button></p>
    </section>
  );
}
