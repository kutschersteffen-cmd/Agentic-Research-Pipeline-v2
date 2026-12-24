import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/reviewQueue.css";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { queryKeys } from "../../../lib/queryClient";
import { useListSearch } from "../../../lib/useListSearch";
import { useMe } from "../../../lib/reviewer";
import { engagementPath } from "../desk/engagements";
import { rulesPath } from "../proxybeacon/policies";
import { errorDetail } from "../proxybeacon/votes";
import { VERBS, beaconWaiting, decide, kindLine, kindName, mayPress, needsLine, reviewApi, reviewKey, stagedLine, titleOf, type ReviewItem, type ReviewQueue, type Verb } from "./review";
import { LoadError } from "../../../components/LoadError";

const rowKey = (i: ReviewItem) => `${i.kind}:${i.ref}`;

/** `#/stewardship/review`: the drafts, overrides, guideline versions, client exceptions and triage items a second person decides. */
export function StewardReviewQueue() {
  const me = useMe();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: reviewKey, queryFn: reviewApi.queue });
  const [busy, setBusy] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  async function press(item: ReviewItem, verb: Verb) {
    const key = rowKey(item);
    setBusy(key);
    setErrors((e) => ({ ...e, [key]: "" }));
    try {
      await decide(item, verb);
      qc.setQueryData<ReviewQueue>(reviewKey, (old) => old && { ...old, items: old.items.filter((i) => rowKey(i) !== key) });
      void qc.invalidateQueries({ queryKey: reviewKey });
      void qc.invalidateQueries({ queryKey: queryKeys.waiting });
    } catch (e) {
      setErrors((all) => ({ ...all, [key]: errorDetail(e) }));
    } finally {
      setBusy(null);
    }
  }

  const items = q.data?.items ?? [];
  const [picked, setPicked] = useState<string | null>(null);
  const { shown, search } = useListSearch(items, (i) => `${kindName(i)} ${titleOf(i)} ${i.company ?? ""} ${stagedLine(i)}`, "Search the queue");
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
                {" · "}
                <a href="#/proxybeacon/policy?view=seasons">See the backtest</a>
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
  }, [item, me, busy, errors]);
  useContextSelection(selection);
  const others = items.some((it) => needsLine(it, me)); // when every item waits for the reader, a column that says so is left out
  return (
    <section className="page scr scr-page rq st-meridian">
      <ArgusScreenHead title="Review Queue" />
      {q.isError && <LoadError what="The review queue" error={q.error} />}
      {q.isPending && <p className="muted loading" role="status">Loading…</p>}
      {q.data && (
        <>
          <h2>Awaiting review ({items.length})</h2>
          {items.length === 0 ? (
            <p className="muted">{me?.approves_own ? "Nothing waits for approval." : "Nothing waits for a second person."}</p>
          ) : (
            <>{search}<div className="scroll-box"><table className="rq-table phone-rows">
              <thead><tr><th>Kind</th><th>Item</th><th>Company</th><th>Staged by</th>{others && <th>Needs</th>}</tr></thead>
              <tbody>
                {shown.map((it) => {
                  const key = rowKey(it);
                  const note = needsLine(it, me);
                  return (
                    <tr key={key} data-row aria-selected={picked === key} onClick={() => pick(picked === key, () => setPicked(key), () => setPicked(null))}>
                      <td className="rq-kind" data-part>{kindName(it)}</td>
                      <td data-name><button type="button" className="rq-pick" aria-expanded={picked === key}>{titleOf(it)}</button></td>
                      <td className="muted">{it.company ?? "–"}</td>
                      <td className="muted" data-wide>{stagedLine(it)}</td>
                      {others && <td className="muted">{note ?? "A decision from you"}</td>}
                    </tr>
                  );
                })}
              </tbody>
            </table></div></>
          )}
          <p className="rq-beacon">
            <a href="#/proxybeacon">{beaconWaiting(q.data)} {beaconWaiting(q.data) === 1 ? "recommendation waits" : "recommendations wait"} in Proxy Desk</a>
            {beaconWaiting(q.data) > 0 && <> · <span className="rq-open">{q.data.to_decide} to decide</span> · {beaconWaiting(q.data) - q.data.to_decide} to confirm</>}
          </p>
        </>
      )}
    </section>
  );
}
