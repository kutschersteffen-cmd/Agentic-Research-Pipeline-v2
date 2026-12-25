import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import { Icon } from "../../../components/Icon";
import type { BlocklistEntry } from "../../../types";
import { VersionsPanel, usePolicy, useActor, words } from "../../../pages/steward/common";

const CATEGORIES = ["overclaiming", "unsupported_claim", "regulated_term", "legal_risk", "other"];

/** `Wording`: the phrases that outreach and client-facing text may not use, as a versioned list. The check flags, a person rewrites. */
export function Wording() {
  const actor = useActor();
  const { info, error, reload } = usePolicy("phrase_blocklist");
  const [list, setList] = useState<{ note?: string; phrases: BlocklistEntry[] } | null>(null);
  useEffect(() => {
    if (info && list === null) setList(info.active as { phrases: BlocklistEntry[] });
  }, [info, list]);
  if (!info || !list) return <p className={error ? "status-text" : "status-text loading"}>{error ?? "Loading…"}</p>;
  const dirty = JSON.stringify(list) !== JSON.stringify(info.active);
  const setEntry = (i: number, patch: Partial<BlocklistEntry>) => setList({ ...list, phrases: list.phrases.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  return (
    <>
      <p className="muted">Phrases flagged in outreach and client-facing text: case-insensitive, whole words. The check flags, a person rewrites; nothing is removed automatically.</p>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Phrase</th><th>Category</th><th>Suggestion</th><th /></tr></thead>
          <tbody>
            {list.phrases.map((p, i) => (
              <tr key={i}>
                <td><input aria-label="Phrase" value={p.phrase} onChange={(e) => setEntry(i, { phrase: e.target.value })} /></td>
                <td>
                  <select aria-label="Category" value={p.category} onChange={(e) => setEntry(i, { category: e.target.value })}>
                    {CATEGORIES.map((c) => <option key={c} value={c}>{words(c)}</option>)}
                  </select>
                </td>
                <td><input aria-label="Suggestion" value={p.suggestion ?? ""} onChange={(e) => setEntry(i, { suggestion: e.target.value })} /></td>
                <td><button className="link-button" onClick={() => setList({ ...list, phrases: list.phrases.filter((_, j) => j !== i) })}>Remove</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="toolbar">
        <button className="secondary" onClick={() => setList({ ...list, phrases: [...list.phrases, { phrase: "", category: "other", suggestion: "" }] })}><Icon name="Add" />Add a phrase</button>
      </div>
      <VersionsPanel
        policyId="phrase_blocklist" info={info} workingCopy={list} dirty={dirty} actor={actor} onSaved={reload}
        onLoad={async (v) => setList((await api.getStewardPolicyVersion("phrase_blocklist", v)) as { phrases: BlocklistEntry[] })}
        onActivated={reload}
      />
    </>
  );
}
