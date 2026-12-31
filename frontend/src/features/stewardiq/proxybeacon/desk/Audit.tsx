import { useDeferredValue } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Icon } from "../../../../components/Icon";
import { useSearchInAddress } from "../../../../lib/useAddressSearch";
import type { IconName } from "../../../../lib/icons";
import { Corrections } from "../Corrections";
import { deskApi, deskKeys, type VoteLogEntry } from "../deskApi";
import { reviewKeys, reviewsApi } from "../reviews";
import { dateTimeText } from "../votes";
import { CsvButtons } from "./CsvButtons";
import { LoadError } from "../../../../components/LoadError";

const ACTION: Record<VoteLogEntry["action"], [word: string, icon: IconName]> = {
  FILINGS_LOADED: ["Filings loaded", "Upload"], FILING_CHECKED: ["Filing checked", "Done"], EVALUATED: ["Evaluated", "Rule"], RATED: ["Rated", "Edit"],
  RATING_REMOVED: ["Rating withdrawn", "Undo"], FACT_CHECKED: ["Fact checked", "Check"], VALUE_ENTERED: ["Value entered", "Source"], COMMITTEES_ENTERED: ["Committees entered", "Committee"],
  CRITERION: ["Criterion", "Criterion"], POLICY: ["Policy", "Policy"], FROZEN: ["Frozen", "Document"],
};


/** `#/proxybeacon/audit`: what was done and by whom (`?view=corrections`: the corrections), with the export of the recommendations. */
export function Audit({ view }: { view: string | null }) {
  const navigate = useNavigate();
  const tab = view === "corrections" ? "corrections" : "log";
  const corrections = useQuery({ queryKey: reviewKeys.corrections, queryFn: reviewsApi.corrections, staleTime: 60_000 });
  const TABS = [["log", "Log"], ["corrections", corrections.data?.length ? `Corrections (${corrections.data.length})` : "Corrections"]] as const;
  return (
    <div className="dk-page">
      <div className="dk-head">
        <div>
          <h2><Icon name="Review" />Audit trail and export of recommendations</h2>
          <p className="pd-quiet">Log of loaded filings, policy changes and ratings by people.</p>
        </div>
        <CsvButtons />
      </div>
      <div className="seg" role="group" aria-label="Audit views">
        {TABS.map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => navigate(id === "log" ? "/proxybeacon/audit" : "/proxybeacon/audit?view=corrections")}>{label}</button>)}
      </div>
      {tab === "log" ? <Log /> : <Corrections />}
    </div>
  );
}

function Log() {
  const [typed, setTyped] = useSearchInAddress();
  const company = useDeferredValue(typed.trim());
  const log = useInfiniteQuery({
    queryKey: deskKeys.log(company),
    queryFn: ({ pageParam }) => deskApi.log(company, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next,
    placeholderData: keepPreviousData,
  });
  const entries = log.data?.pages.flatMap((p) => p.entries) ?? [];
  return (
    <section className="dk-log" aria-label="Log">
      <div className="list-search"><input type="search" aria-label="Company" placeholder="Search by company" value={typed} onChange={(e) => setTyped(e.target.value)} /></div>
      {log.isError && <LoadError what="The log" error={log.error} />}
      {log.isPending && <p className="pd-quiet loading">Loading the log…</p>}
      {log.isSuccess && entries.length === 0 && <p className="pd-quiet">{company ? "No entry for this company." : "Nothing has been done yet."}</p>}
      <ol className="dk-entries">
        {entries.map((e, i) => {
          const [word, icon] = ACTION[e.action];
          return (
            <li key={`${e.at}-${i}`}>
              <span className="dk-action"><Icon name={icon} />{word}</span>
              <span className="dk-detail">{e.company && <b>{e.company}:</b>} {e.detail}</span>
              <span className="dk-by pd-quiet">{e.by}</span>
              <time className="dk-at pd-quiet" dateTime={e.at}>{dateTimeText(e.at)}</time>
            </li>
          );
        })}
      </ol>
      {log.hasNextPage && <button type="button" className="secondary" disabled={log.isFetchingNextPage} aria-busy={log.isFetchingNextPage} onClick={() => void log.fetchNextPage()}>Show more</button>}
    </section>
  );
}
