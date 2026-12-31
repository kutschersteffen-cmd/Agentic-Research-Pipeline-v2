import { RowsLoading } from "../../../components/ui/RowsLoading";
import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/reviewQueue.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { EmptyCard } from "../../../components/EmptyCard";
import { Icon } from "../../../components/Icon";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { queryKeys } from "../../../lib/queryClient";
import { useListSearch } from "../../../lib/useListSearch";
import { useMe } from "../../../lib/reviewer";
import { DESK } from "../desk/api";
import { engagementPath } from "../desk/engagements";
import { rulesPath } from "../proxybeacon/policies";
import { errorDetail } from "../proxybeacon/votes";
import { ApprovedLetters } from "./ApprovedLetters";
import { KIND_ICONS, VERBS, beaconWaiting, decide, kindLabel, kindLine, kindName, mayPress, needsLine, reviewApi, reviewKey, stagedLine, titleOf, type ReviewItem, type ReviewQueue, type Verb } from "./review";
import { LoadError } from "../../../components/LoadError";
import { GAP } from "../../../lib/gap";

const rowKey = (i: ReviewItem) => `${i.kind}:${i.ref}`;

/** `#/stewardship/review`: the drafts, overrides, guideline versions, client exceptions and triage items a second person decides. */
export function StewardReviewQueue() {
  const me = useMe();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const [busy, setBusy] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [chosen, setKind] = useState<string | null>(null); // the chip: one kind, or all
  const items = q.data?.items ?? [];
  const kinds = [...new Set(items.map(kindLabel))];
  const kind = chosen && kinds.includes(chosen) ? chosen : null; // a kind whose last entry is decided falls back to All
  const [picked, setPicked] = useState<string | null>(null);
  const { shown, search } = useListSearch(items, (i) => `${kindName(i)} ${titleOf(i)} ${i.company ?? ""} ${stagedLine(i)}`, "Search the queue");
  const listed = kind ? shown.filter((i) => kindLabel(i) === kind) : shown;
  const listedNow = useRef(listed); // `press` lives in the panel's memo and must see the list as it is now
  useEffect(() => { listedNow.current = listed; });

  async function press(item: ReviewItem, verb: Verb) {
    const key = rowKey(item);
    setBusy(key);
    setErrors((e) => ({ ...e, [key]: "" }));
    try {
      await decide(item, verb);
      const same = listedNow.current; // the list as shown, search included
      const at = same.findIndex((i) => rowKey(i) === key);
      const next = same[at + 1] ?? same[at - 1]; // the next entry opens; the last one hands over to the one before it
      setPicked(next ? rowKey(next) : null);
      qc.setQueryData<ReviewQueue>(reviewKey, (old) => old && { ...old, items: old.items.filter((i) => rowKey(i) !== key) });
      void qc.invalidateQueries({ queryKey: reviewKey });
      void qc.invalidateQueries({ queryKey: queryKeys.waiting });
      void qc.invalidateQueries({ queryKey: [...DESK, "drafts"] }); // an approved letter may wait to be sent
    } catch (e) {
      setErrors((all) => ({ ...all, [key]: errorDetail(e) }));
    } finally {
      setBusy(null);
    }
  }

  const pick = useRowPick();
  const item = items.find((i) => rowKey(i) === picked) ?? null;
  // Every detail and the decision are in the context panel's Item tab (spec research-workbench, slice 7).
  const selection = useMemo<PanelSelection | null>(() => {
    if (!item) return null;
    const key = rowKey(item);
    const note = needsLine(item, me);
    const verbs = VERBS[item.kind].filter((v) => mayPress(item, v, me));
    return {
      title: titleOf(item),
      detail: kindLine(item),
      panes: [{
        id: "item",
        label: "Item",
        content: (
          <>
            <p className="muted">{stagedLine(item)}</p>
            {item.engagement_id && <a className="button-link" href={engagementPath(item.engagement_id, "letter")}>Read the letter</a>}
            {item.kind === "guideline_version" && (
              <p>
                <a href={`#${rulesPath(Number(item.ref))}`}>Read its rules</a>
                {GAP}
                <a href="#/proxybeacon/policy?tab=seasons">See the backtest</a>
              </p>
            )}
            <div data-box="decision">
              <div className="rq-actions">
                {verbs.map((v, i) => (
                  <button key={v} type="button" className={i === 0 ? undefined : "secondary"} disabled={busy !== null} aria-busy={busy !== null} onClick={() => void press(item, v)}>{v}</button>
                ))}
                {note && <span className="muted">{note}</span>}
              </div>
              {errors[key] && <p className="error-text" role="alert">{errors[key]}</p>}
            </div>
          </>
        ),
      }],
      tabs: {},
      clearOnEscape: () => setPicked(null),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `press` only reads the state listed here and stable setters
  }, [item, me, busy, errors, kind, items]);
  useContextSelection(selection);

  const mine = items.filter((i) => !needsLine(i, me)).length; // those this person may decide
  const waiting = items.length - mine;
  return (
    <section className="page scr scr-page rq st-meridian">
      <ArgusScreenHead title="Review Queue" />
      {q.isError && <LoadError what="The review queue" error={q.error} />}
      {q.isPending && <RowsLoading rows={8} what="Loading…" compact />}
      {q.data && (
        <>
          <div className="rq-first">
            {items.length > 0 ? (
              <p className="rq-need" data-amber={mine > 0 || undefined}>
                <Icon name="Waiting for you" />
                {mine > 0 ? `${mine} need${mine === 1 ? "s" : ""} your decision` : "Nothing for you to decide"}
                {waiting > 0 && mine > 0 && <span className="muted">{GAP}{waiting} wait for someone else</span>}
              </p>
            ) : <span />}
            <a className="button-link" href="#/proxybeacon"><Icon name="Vote" />{beaconWaiting(q.data)} {beaconWaiting(q.data) === 1 ? "recommendation waits" : "recommendations wait"} in Proxy Desk</a>
          </div>
          {beaconWaiting(q.data) > 0 && <p className="muted rq-beacon"><span className="rq-open">{q.data.to_decide} to decide</span>{GAP}{beaconWaiting(q.data) - q.data.to_decide} to confirm</p>}
          {items.length === 0 ? (
            <EmptyCard title={me?.approves_own ? "Nothing waits for approval." : "Nothing waits for a second person."} text="Drafts, overrides, guideline versions, client exceptions and open notes that need a decision stand here." />
          ) : (
            <>
              {kinds.length > 1 && (
                <div className="chips" role="group" aria-label="Kind">
                  <button type="button" aria-pressed={kind === null} onClick={() => setKind(null)}>All</button>
                  {kinds.map((k) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(kind === k ? null : k)}>{k}</button>)}
                </div>
              )}
              {search}
              <div className="scroll-box"><table className="rq-table phone-rows">
                <thead><tr><th>What</th><th>Kind</th></tr></thead>
                <tbody>
                  {listed.map((it) => {
                    const key = rowKey(it);
                    const note = needsLine(it, me);
                    return (
                      <tr key={key} data-row aria-selected={picked === key} onClick={() => pick(picked === key, () => setPicked(key), () => setPicked(null))}>
                        <td data-name>
                          {it.company && <small className="muted rq-company">{it.company}</small>}
                          <button type="button" className="rq-pick" aria-expanded={picked === key}>{titleOf(it)}</button>
                          {note && <small className="muted rq-company">{note}</small>}
                        </td>
                        <td className="rq-kind" data-part><Icon name={KIND_ICONS[it.kind]} />{kindName(it)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table></div>
            </>
          )}
          <ApprovedLetters />
        </>
      )}
    </section>
  );
}
