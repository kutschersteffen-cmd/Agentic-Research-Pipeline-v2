import { useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { Icon } from "../../../components/Icon";
import type { BlocklistEntry } from "../../../types";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { VersionsPanel, usePolicy, useActor } from "../../../pages/steward/common";

/** The categories of a phrase, with the words the screen says for each. */
const CATEGORIES: [id: string, label: string][] = [["overclaiming", "Claims too much"], ["unsupported_claim", "No evidence"], ["regulated_term", "Regulated term"], ["legal_risk", "Legal risk"], ["other", "Other"]];
const labelOf = (id: string) => CATEGORIES.find(([c]) => c === id)?.[1] ?? id.replaceAll("_", " ");

/** `Wording`: the phrases that outreach and client-facing text may not use, as a versioned list. The check flags, a person rewrites. */
export function Wording() {
  const actor = useActor();
  const { info, error, reload } = usePolicy("phrase_blocklist");
  const [list, setList] = useState<{ note?: string; phrases: BlocklistEntry[] } | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [fresh, setFresh] = useState("");
  const [kept, setKept] = useState<number[] | null>(null); // the rows the search and the chip matched when they were set: a row stays while its phrase is edited
  const [focusLast, setFocusLast] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (info && list === null) setList(info.active as { phrases: BlocklistEntry[] });
  }, [info, list]);
  // After Add phrase: scroll to the new row and put the cursor in its phrase.
  useEffect(() => {
    if (!focusLast || !list) return;
    const rows = box.current?.querySelectorAll<HTMLInputElement>("tbody tr td[data-name] input");
    const input = rows?.[rows.length - 1];
    if (!input) return;
    input.scrollIntoView?.({ block: "center" });
    input.focus();
    setFocusLast(false);
  }, [focusLast, list]);
  const dirty = !!info && !!list && JSON.stringify(list) !== JSON.stringify(info.active);
  const { question } = useLeaveQuestion(dirty || fresh.trim() !== "", () => {}, undefined, { typed: true });
  if (!info || !list) return <p className={error ? "status-text" : "status-text loading"}>{error ?? "Loading…"}</p>;
  const setEntry = (i: number, patch: Partial<BlocklistEntry>) => setList({ ...list, phrases: list.phrases.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  const matching = (phrases: BlocklistEntry[], text: string, cat: string) => {
    const q = text.trim().toLowerCase();
    return phrases.flatMap((p, i) => ((cat === "" || p.category === cat) && (q === "" || p.phrase.toLowerCase().includes(q)) ? [i] : []));
  };
  const filter = (text: string, cat: string, phrases = list.phrases) => { setSearch(text); setCategory(cat); setKept(text.trim() === "" && cat === "" ? null : matching(phrases, text, cat)); };
  const shown = (kept ?? list.phrases.map((_, i) => i)).map((i) => ({ p: list.phrases[i], i }));
  // The new row is always in sight: the filters that would hide it are cleared, and the row gets the focus.
  const add = () => {
    filter("", "");
    setList({ ...list, phrases: [...list.phrases, { phrase: fresh.trim(), category: "other", suggestion: "" }] });
    setFresh("");
    setFocusLast(true);
  };
  return (
    <>
      {question}
      <p className="muted wd-note">These phrases are marked in letters and in texts for clients. A person rewrites them, nothing is removed by itself.</p>
      <div className="wd-bar">
        <input type="search" className="wd-find" placeholder="Search phrase" aria-label="Search phrase" value={search} onChange={(e) => filter(e.target.value, category)} />
        <div className="chips" role="group" aria-label="Category">
          <button type="button" aria-pressed={category === ""} onClick={() => filter(search, "")}>All</button>
          {CATEGORIES.slice(0, 4).map(([c, label]) => <button key={c} type="button" aria-pressed={category === c} onClick={() => filter(search, category === c ? "" : c)}>{label}</button>)}
        </div>
        <div className="wd-add">
          <input type="text" placeholder="New phrase" aria-label="New phrase" value={fresh} onChange={(e) => setFresh(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} />
          <button className="secondary" type="button" onClick={add}><Icon name="Add" />Add phrase</button>
        </div>
      </div>
      {shown.length === 0 ? <p className="muted">No phrase matches.</p> : (
        <div className="scroll-box" ref={box}>
          <table className="data-table phone-rows wd-table">
            <thead><tr><th>Phrase</th><th>Why</th><th>Better</th><th><span className="visually-hidden">Remove</span></th></tr></thead>
            <tbody>
              {shown.map(({ p, i }) => (
                <tr key={i}>
                  <td data-name><input aria-label="Phrase" value={p.phrase} onChange={(e) => setEntry(i, { phrase: e.target.value })} /></td>
                  <td data-label="Why">
                    <select aria-label="Category" value={p.category} onChange={(e) => setEntry(i, { category: e.target.value })}>
                      {CATEGORIES.map(([c, label]) => <option key={c} value={c}>{label}</option>)}
                      {!CATEGORIES.some(([c]) => c === p.category) && <option value={p.category}>{labelOf(p.category)}</option>}
                    </select>
                  </td>
                  <td data-label="Better"><input aria-label="Suggestion" value={p.suggestion ?? ""} onChange={(e) => setEntry(i, { suggestion: e.target.value })} /></td>
                  <td data-do><button type="button" className="wd-remove" aria-label="Remove" title="Remove" onClick={() => { setList({ ...list, phrases: list.phrases.filter((_, j) => j !== i) }); setKept(kept && kept.filter((j) => j !== i).map((j) => (j > i ? j - 1 : j))); }}><Icon name="Remove" /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <VersionsPanel
        policyId="phrase_blocklist" info={info} workingCopy={list} dirty={dirty} actor={actor} onSaved={reload}
        onLoad={async (v) => { const loaded = (await api.getStewardPolicyVersion("phrase_blocklist", v)) as { phrases: BlocklistEntry[] }; setList(loaded); filter(search, category, loaded.phrases); }}
        onActivated={reload}
      />
    </>
  );
}
