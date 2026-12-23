import "../../../styles/caseStudies.css";
import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useListSearch } from "../../../lib/useListSearch";
import { errorDetail } from "../proxybeacon/votes";
import { FORMATS, caseStudyApi, caseStudyKeys, collectionBlock, pagePath, type CaseStudyRow, type Format } from "./caseStudies";

const theme = (t: string) => t.replace(/_/g, " ");

/** `#/engagements/case-studies`: every issue with its released versions and problems; tick some and download them as one file. */
export function CaseStudyList() {
  const list = useQuery({ queryKey: caseStudyKeys.list, queryFn: caseStudyApi.list });
  const [themeFilter, setThemeFilter] = useState("");
  const [releasedOnly, setReleasedOnly] = useState(false);
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const [anonymous, setAnonymous] = useState(false);
  const [format, setFormat] = useState<Format>("pptx");
  const rows = useMemo(() => list.data ?? [], [list.data]);
  const themes = useMemo(() => [...new Set(rows.map((r) => r.theme))].sort(), [rows]);
  const filtered = rows.filter((r) => (!themeFilter || r.theme === themeFilter) && (!releasedOnly || r.released.named || r.released.anonymous));
  const { shown, search } = useListSearch(filtered, (r) => `${r.company} ${theme(r.theme)} ${r.period}`, "Search case studies");
  // A ticked row the filter hides is not sent. One the search hides is: people search, tick, and search for the next one.
  const chosen = new Set(filtered.filter((r) => ticked.has(r.issue_id)).map((r) => r.issue_id));
  const block = collectionBlock(rows, chosen, anonymous);
  const download = useMutation({ mutationFn: () => caseStudyApi.collection(rows.filter((r) => chosen.has(r.issue_id)), anonymous, format) });
  const toggle = (r: CaseStudyRow) => setTicked((old) => { const next = new Set(old); if (!next.delete(r.issue_id)) next.add(r.issue_id); return next; });

  return (
    <section aria-labelledby="cs-list" className="cs">
      <h2 id="cs-list">Case studies</h2>
      {list.isError && <p className="error-text" role="alert">{errorDetail(list.error)}</p>}
      {list.isPending && <p className="muted loading" role="status">Loading…</p>}
      {list.data && (
        <>
          <div className="eng-form cs-filters">
            <label>Theme
              <select value={themeFilter} onChange={(e) => setThemeFilter(e.target.value)}>
                <option value="">All themes</option>
                {themes.map((t) => <option key={t} value={t}>{theme(t)}</option>)}
              </select>
            </label>
            <label className="cs-check"><input type="checkbox" checked={releasedOnly} onChange={(e) => setReleasedOnly(e.target.checked)} />Released only</label>
          </div>
          {rows.length === 0 && <p className="muted">No engagement issues yet.</p>}
          {search}
          {rows.length > 0 && (
            <div className="cs-scroll scroll-box">
              <table className="eng-table cs-table">
                <thead><tr><th><span className="cs-sr">Tick</span></th><th>Company</th><th>Theme</th><th>Period</th><th>Released</th><th>Problems</th></tr></thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.issue_id}>
                      <td><input type="checkbox" aria-label={`Tick ${r.company}: ${theme(r.theme)}`} checked={ticked.has(r.issue_id)} onChange={() => toggle(r)} /></td>
                      <td><a href={pagePath(r.company_id, r.issue_id)}>{r.company}</a></td>
                      <td>{theme(r.theme)}</td>
                      <td className="muted">{r.period}</td>
                      <td>{[r.released.named && "named", r.released.anonymous && "anonymous"].filter(Boolean).join(", ") || <span className="muted">not released</span>}</td>
                      <td className={r.problems ? "eng-amber" : "muted"}>{r.problems || "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {filtered.length === 0 && rows.length > 0 && <p className="muted">No case study matches the filter.</p>}
          <div className="eng-form cs-collection">
            <label>Format
              <select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
                {FORMATS.map(([f, label]) => <option key={f} value={f}>{label}</option>)}
              </select>
            </label>
            <label className="cs-check"><input type="checkbox" checked={anonymous} onChange={(e) => setAnonymous(e.target.checked)} />Anonymous</label>
            <button type="button" disabled={block !== null || download.isPending} aria-busy={download.isPending} aria-describedby="cs-reason" onClick={() => download.mutate()}>Download collection</button>
            <p id="cs-reason" className="muted cs-reason">{block ?? `${chosen.size} ticked.`}</p>
            {download.isError && <p className="error-text" role="alert">{errorDetail(download.error)}</p>}
          </div>
        </>
      )}
    </section>
  );
}
