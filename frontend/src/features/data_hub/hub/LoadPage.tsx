import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { API_BASE } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { Question } from "../../../components/ui/Modal";
import { isNotFound } from "../../../lib/apiError";
import { when } from "../../../lib/runs";
import { useHubAccess } from "../release/access";
import { refusalOf, useStep } from "../release/api";
import { dayText } from "../release/format";
import { HubPage, NotRead, Section } from "../release/parts";
import { loadQuery, undoLoad, type LoadDetail } from "./api";
import { counted, FEED_NAMES, FEEDS, feedHref } from "./hubText";
import { Jumps } from "./Jumps";
import { LoadStatus } from "./Loads";
import { Parts } from "./LoadParts";
import { NoAccess } from "./parts";
import { useDenied } from "./useOverview";
import { Icon } from "../../../components/Icon";

/** `#/feeds/loads/<load_id>`: what one load brought, and the way to take it out again while its state collects. */
export function LoadPage({ loadId }: { loadId: string }) {
  const denied = useDenied();
  const read = useQuery({ ...loadQuery(loadId), enabled: !denied });
  const feed = read.data?.feed;
  return (
    <HubPage title="Load" above={[FEEDS, ...(feed ? [{ label: FEED_NAMES[feed], href: feedHref(feed) }] : [])]}>
      {denied ? <NoAccess />
        : read.data ? <Content load={read.data} />
        : <NotRead read={read} failed={isNotFound(read.error) ? "There is no such load." : "ARP could not read this load. What is in use has not changed."} />}
    </HubPage>
  );
}

function Content({ load }: { load: LoadDetail }) {
  const { mayPrepare } = useHubAccess();
  const [asking, setAsking] = useState(false);
  const collects = load.status === "new";
  return (
    <>
      <div className="dr-status">
        <div>
          <h2>{load.name || load.file_name || "File"}{load.as_of && ` of ${dayText(load.as_of)}`}</h2>
          <p>{counted(load.rows, "row")}{load.file_name && ` from ${load.file_name}`}, {when(load.loaded_at)}{load.loaded_by && ` by ${load.loaded_by}`}. <LoadStatus load={load} /></p>
          {load.detail && <p>{load.detail}</p>}
        </div>
        <span className="wg-actions">
          {load.rows > 0 && <FileLink className="button-link secondary" url={`${API_BASE}/api/data-hub/loads/${encodeURIComponent(load.load_id)}.csv`} name={`load-${load.load_id}.csv`}>Export rows</FileLink>}
          {mayPrepare && collects && <button type="button" className="secondary" onClick={() => setAsking(true)}><Icon name="Undo" />Undo this load</button>}
        </span>
      </div>
      {load.parts.length > 0 && <Section title="What it brought"><Parts feed={load.feed} parts={load.parts} /></Section>}
      {load.jumps.length > 0 && <Section title="Values that changed a lot"><Jumps load={load} mayDecide={mayPrepare && collects} /></Section>}
      {asking && <AskUndo load={load} onClose={() => setAsking(false)} />}
    </>
  );
}

function AskUndo({ load, onClose }: { load: LoadDetail; onClose: () => void }) {
  const undo = useStep(() => undoLoad(load.load_id), onClose);
  return (
    <Question title="Undo this load?" onNo={onClose} foot={(
      <>
        <button type="button" className="secondary" onClick={onClose}>Keep it</button>
        <button type="button" className="btn-primary" disabled={undo.isPending} aria-busy={undo.isPending} onClick={() => undo.mutate()}><Icon name="Undo" />Undo load</button>
      </>
    )}>
      <p>{load.rows === 1 ? "1 row leaves" : `${counted(load.rows, "row")} leave`} the new state. The data in use does not change. The load stays in the history, and the file can be loaded again.</p>
      {undo.isError && <p className="error-text" role="alert">{refusalOf(undo.error)}</p>}
    </Question>
  );
}
