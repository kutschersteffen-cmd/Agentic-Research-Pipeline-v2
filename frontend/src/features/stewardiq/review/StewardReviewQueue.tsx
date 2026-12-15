import "../../../styles/reviewQueue.css";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ScreenHead } from "../../../components/ScreenHead";
import { SignedInAs } from "../../../components/SignedInAs";
import { WorkspaceDrawing } from "../../../components/WorkspaceDrawing";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { queryKeys } from "../../../lib/queryClient";
import { useMe } from "../../../lib/reviewer";
import { errorDetail } from "../proxybeacon/votes";
import { KIND_LABELS, VERBS, beaconWaiting, decide, kindLine, mayPress, needsLine, reviewApi, reviewKey, stagedLine, type ReviewItem, type ReviewQueue, type Verb } from "./review";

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
  const pick = useRowPick();
  const item = items.find((i) => rowKey(i) === picked) ?? null;
  // Every detail and the decision are in the context panel's Item tab (spec research-workbench, slice 7).
  const selection = useMemo<PanelSelection | null>(() => {
    if (!item) return null;
    const key = rowKey(item);
    const note = needsLine(item, me);
    const verbs = VERBS[item.kind].filter((v) => mayPress(item, v, me));
    return {
      title: item.title,
      detail: kindLine(item),
      panes: [{
        id: "item",
        label: "Item",
        content: (
          <>
            <p className="muted">{stagedLine(item)}</p>
            {item.kind === "outreach_draft" && <a className="button-link" href="#/stewardship/drafting">Open in Drafting</a>}
            <div data-box="decision">
              <div className="rq-actions">
                {verbs.map((v, i) => (
                  <button key={v} type="button" className={i === 0 ? undefined : "secondary"} disabled={busy !== null} onClick={() => void press(item, v)}>{v}</button>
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
  return (
    <div className="page scr-page rq">
      <ScreenHead
        workspace={["StewardIQ", "#/stewardiq"]}
        crumbs={[["Review Queue"]]}
        title="Review Queue"
        lead="Outreach drafts, vote overrides, guideline versions and client exceptions wait here for a second person."
        icon={<span className="scr-drawing"><WorkspaceDrawing id="stewardiq" accent={null} known fit /></span>}
        aside={<SignedInAs compact />}
      />
      {q.isError && <p className="error-text" role="alert">{errorDetail(q.error)}</p>}
      {q.isPending && <p className="muted" role="status">Loading…</p>}
      {q.data && (
        <>
          <h2>Awaiting review ({items.length})</h2>
          {items.length === 0 ? (
            <p className="muted">Nothing waits for a second person.</p>
          ) : (
            <table className="rq-table">
              <thead><tr><th>Kind</th><th>Item</th><th>Company</th><th>Staged by</th><th>Needs</th></tr></thead>
              <tbody>
                {items.map((it) => {
                  const key = rowKey(it);
                  const note = needsLine(it, me);
                  return (
                    <tr key={key} data-row aria-selected={picked === key} onClick={() => pick(picked === key, () => setPicked(key), () => setPicked(null))}>
                      <td className="rq-kind">{it.category_label ?? KIND_LABELS[it.kind]}</td>
                      <td><button type="button" className="rq-pick" aria-expanded={picked === key}>{it.title}</button></td>
                      <td className="muted">{it.company ?? "–"}</td>
                      <td className="muted">{stagedLine(it)}</td>
                      <td className="muted">{note ?? "A decision from you"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          <p className="rq-beacon">
            <a href="#/proxybeacon">{beaconWaiting(q.data)} {beaconWaiting(q.data) === 1 ? "recommendation waits" : "recommendations wait"} in ProxyBeacon</a>
          </p>
        </>
      )}
    </div>
  );
}
