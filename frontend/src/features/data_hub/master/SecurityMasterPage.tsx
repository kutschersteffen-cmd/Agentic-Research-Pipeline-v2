import "../../../styles/widgets.css";
import "../../../styles/portfolios.css";
import "./master.css";
import { useContext, useEffect, useRef, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PanelHideContext } from "../../../lib/contextPanel";
import { AllCompanies } from "./AllCompanies";
import { ListedTwice } from "./ListedTwice";
import { OneCompany } from "./OneCompany";
import { changesQuery, toMatchQuery, twiceQuery, type Change } from "./queries";
import { ChangeTable, Failure, NotRead, count, useUndo } from "./Shared";
import { ToMatch } from "./ToMatch";
import { Icon } from "../../../components/Icon";

const TABS = [["match", "To match"], ["twice", "Listed twice"], ["companies", "All companies"], ["changes", "Changes"]] as const;
/** What a tab may tell the page: the changes just made, which it can take back. */
export type Done = (text: string, changes: Change[]) => void;

/** `#/securityMaster` (spec data-hub, slice 3): which security belongs to which company. `?tab=` names the tab, `?company=` one company. */
export function SecurityMasterPage() {
  const [params] = useSearchParams();
  const company = params.get("company");
  const tab = TABS.find(([id]) => id === params.get("tab"))?.[0] ?? "match";
  const numbers = { match: useQuery(toMatchQuery).data?.rows.length, twice: useQuery(twiceQuery).data?.groups.length } as Partial<Record<string, number>>;
  const tabs = useRef<HTMLDivElement>(null);
  useEffect(() => { // on a phone the tab may lie beyond the edge
    const chosen = tabs.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (tabs.current && chosen) tabs.current.scrollLeft = chosen.offsetLeft - tabs.current.offsetLeft;
  }, [tab, company, numbers.match, numbers.twice]);
  const [done, setDone] = useState<{ text: string; changes: Change[] } | null>(null);
  const undo = useUndo(() => setDone(null));
  const hidePanel = useContext(PanelHideContext);
  const onDone: Done = (text, changes) => { undo.reset(); setDone({ text, changes }); hidePanel(); };

  const message = (
    <div className="sm-message">
      {done && <span role="status">{done.text}</span>}
      {done && done.changes.length > 0 && <button type="button" disabled={undo.isPending} aria-busy={undo.isPending} onClick={() => undo.mutate(done.changes.map((c) => c.change_id))}><Icon name="Undo" />Undo</button>}
      <Failure error={undo.error} />
    </div>
  );
  if (company) return <div className="page wb-page pf-page sm-page"><OneCompany key={company} companyId={company} message={message} onDone={onDone} /></div>;
  return (
    <div className="page wb-page pf-page sm-page">
      <header><div className="page-bar"><h1>Security Master</h1></div></header>
      <div className="wb-tabs" ref={tabs} role="tablist" aria-label="Security Master">
        {TABS.map(([id, label]) => (
          <a key={id} role="tab" href={`#/securityMaster?tab=${id}`} aria-selected={id === tab}>{label}{!!numbers[id] && <>{" "}<span className="muted">{count(numbers[id])}</span></>}</a>
        ))}
      </div>
      {message}
      {tab === "match" && <ToMatch onDone={onDone} />}
      {tab === "twice" && <ListedTwice onDone={onDone} />}
      {tab === "companies" && <AllCompanies onDone={onDone} />}
      {tab === "changes" && <Changes />}
    </div>
  );
}

function Changes() {
  const list = useInfiniteQuery(changesQuery);
  if (!list.data) return <NotRead query={list} what="the changes" />;
  const changes = list.data.pages.flat();
  return (
    <>
      {changes.length === 0 ? <p className="muted">No changes yet.</p> : <ChangeTable changes={changes} />}
      {list.hasNextPage && <button type="button" className="sm-more" disabled={list.isFetchingNextPage} aria-busy={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>Show older changes</button>}
      <p className="muted sm-foot">Merges before 23 Dec 2026 cannot be undone.</p>
    </>
  );
}
