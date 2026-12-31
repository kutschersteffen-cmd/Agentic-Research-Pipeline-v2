import { Fragment, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Fold } from "../../../components/workbench/Fold";
import type { S } from "../../../types";
import type { OpenSource } from "./CompanyPage";
import type { GapId } from "./ExtractMissing";
import { ConfirmVerdict, InvolvementTrail } from "./InvolvementTrail";
import type { ActivityVerdict } from "./involvement";
import { useGaps } from "./companyQueries";
import { ledgerBlocks, type Block } from "./ledgerBlocks";
import { searchBlock } from "./ledgerSearch";
import { useFactTrail } from "./useFactTrail";
import { useLedgerData } from "./useLedgerData";
import "./ledger.css";

const FIRST_OPEN = "financials";

/** The Ledger tab (spec company-page, slice 3): everything stored about the company, one line per topic that opens and closes. `?open=` names the open one. */
export function CompanyLedger({ head, onExtract, openSource, openId }: { head: S["LedgerHead"]; onExtract?: (gap: GapId) => void; openSource: OpenSource; openId?: string }) {
  const asked = useSearchParams()[0].get("open");
  const { data, error } = useLedgerData(head);
  const { selected, trailError, openFact, viewer } = useFactTrail();
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const openActivity = ({ activity, name }: ActivityVerdict) => openSource({
    id: activity, title: name, detail: `${head.name}, controversial activities`, pane: "Evidence",
    node: () => <InvolvementTrail key={activity} companyId={head.id} company={head.name} activity={activity} />, foot: <ConfirmVerdict key={activity} companyId={head.id} activity={activity} />,
  });
  return (
    <div className="ledger">
      <h2 className="visually-hidden">Ledger</h2>
      {error && <p className="error-text" role="alert">Some of the ledger could not be loaded: {error}</p>}
      {trailError && selected == null && <p className="error-text" role="alert">{trailError}</p>}
      <LedgerBlocks key={asked} blocks={ledgerBlocks(data, openFact, openActivity, openId)} failed={data.failed} asked={asked} companyId={head.id} onExtract={onExtract} />
      {viewer}
    </div>
  );
}

/** The blocks an extraction can fill, by the id of the missing value. */
const GAP_OF: Record<string, GapId> = { segments: "segments", transition: "transition" };

function MissingBlock({ block, companyId, onExtract }: { block: Block; companyId: string; onExtract?: (gap: GapId) => void }) {
  const gap = useGaps(companyId).data?.gaps.find((g) => g.id === GAP_OF[block.id]);
  return <>{block.title}{gap && onExtract && <> <button type="button" className="link-button" title={`Extract ${block.title}`} onClick={() => onExtract(gap.id)}>extract</button></>}</>;
}

function LedgerBlocks({ blocks, failed, asked, companyId, onExtract }: { blocks: Block[]; failed: Set<string>; asked: string | null; companyId: string; onExtract?: (gap: GapId) => void }) {
  const drawn = blocks.filter((b) => b.body);
  const absent = blocks.filter((b) => !b.body);
  const missing = absent.filter((b) => !failed.has(b.id));
  const unread = absent.filter((b) => failed.has(b.id));
  const [open, setOpen] = useState(() => {
    const first = [asked, FIRST_OPEN].find((id) => drawn.some((b) => b.id === id)) ?? drawn[0]?.id;
    return new Set([first]);
  });
  const [words, setWords] = useState("");
  const [found, setFound] = useState<Set<string> | null>(null); // the blocks that match; null while nothing is searched
  const list = useRef<HTMLDivElement>(null);
  const allOpen = drawn.every((b) => open.has(b.id));

  function search(text: string) {
    setWords(text);
    const wanted = text.toLowerCase().split(/\s+/).filter(Boolean);
    const folds = [...list.current!.querySelectorAll<HTMLDetailsElement>(".wb-fold")];
    const matching = folds.filter((block) => searchBlock(block, wanted));
    if (!wanted.length) for (const fold of folds) fold.open = open.has(fold.id.replace("ledger-", "")); // also a block closed by hand during the search
    setFound(wanted.length ? new Set(matching.map((block) => block.id)) : null);
  }

  /** A search opens the blocks itself, so what the reader had open is only noted outside of one. */
  function toggled(id: string, isOpen: boolean) {
    if (found || open.has(id) === isOpen) return;
    setOpen((before) => new Set(isOpen ? [...before, id] : [...before].filter((x) => x !== id)));
  }

  return (
    <>
      <div className="ledger-tools">
        <input type="search" className="wb-search" placeholder="Search the ledger" aria-label="Search the ledger" value={words} onChange={(e) => search(e.target.value)} />
        <button type="button" className="ledger-all" disabled={!!found} onClick={() => setOpen(new Set(allOpen ? [] : drawn.map((b) => b.id)))}>{allOpen ? "Close all" : "Open all"}</button>
      </div>
      <div ref={list}>
        {drawn.map((b) => (
          <Fold key={b.id} id={`ledger-${b.id}`} title={b.title} summary={b.summary} end={b.count} hidden={!!found && !found.has(`ledger-${b.id}`)}
            open={found ? found.has(`ledger-${b.id}`) : open.has(b.id)} onToggle={(isOpen) => toggled(b.id, isOpen)}>
            {b.body}
          </Fold>
        ))}
      </div>
      {found?.size === 0 && <p className="muted" role="status">Nothing found for “{words.trim()}”.</p>}
      {!found && unread.length > 0 && <p className="muted">Not loaded: {unread.map((b) => b.title).join(", ")}.</p>}
      {!found && missing.length > 0 && <p className="muted ledger-missing">No data yet: {missing.map((b, i) => <Fragment key={b.id}>{i > 0 && ", "}<MissingBlock block={b} companyId={companyId} onExtract={onExtract} /></Fragment>)}.</p>}
    </>
  );
}
