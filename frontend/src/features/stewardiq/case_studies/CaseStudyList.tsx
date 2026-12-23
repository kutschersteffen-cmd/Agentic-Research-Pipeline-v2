import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { dayMonth } from "../../../lib/issuer360";
import { useListSearch } from "../../../lib/useListSearch";
import { Waiting } from "../desk/DeskPage";
import { useEngagements } from "../desk/engagementApi";
import { goalText, RESULTS } from "../desk/engagements";
import { StageDots } from "../desk/StageDots";
import { errorDetail } from "../proxybeacon/votes";
import { Switch } from "../voting/Switch";
import { FORMATS, caseStudyApi, caseStudyKeys, collectionBlock, collectionOf, newestFirst, pagePath, releasedText, type Format, type ListedCaseStudy } from "./caseStudies";

type Shown = "all" | "open" | "closed";
const COLUMNS = ["Company", "Goal", "Theme", "Stage or result", "Updated", "Version", "Released"];

/** One case study per engagement, the one updated last on top. Ticked ones, or all released ones, download as one file. */
export function CaseStudyList() {
  const studies = useQuery({ queryKey: caseStudyKeys.list, queryFn: caseStudyApi.list });
  const open = useEngagements("open");
  const closed = useEngagements("closed");
  const rows = useMemo(() => newestFirst(studies.data ?? [], [...(open.data ?? []), ...(closed.data ?? [])]), [studies.data, open.data, closed.data]);
  const failed = [studies, open, closed].find((q) => q.error) ?? [studies, open, closed].find((q) => q.isPending);
  return failed ? <Waiting query={failed} /> : <Listed rows={rows} />;
}

function Listed({ rows }: { rows: ListedCaseStudy[] }) {
  const [state, setState] = useState<Shown>("all");
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const navigate = useNavigate();
  const ended = rows.filter((r) => r.engagement.result !== null);
  const of: Record<Shown, ListedCaseStudy[]> = { all: rows, open: rows.filter((r) => r.engagement.result === null), closed: ended };
  const { shown, search } = useListSearch(of[state], ({ engagement: e }) => [e.company, goalText(e), e.theme, e.step].join(" "), "Search case studies");
  const toggle = (id: string) => setTicked((old) => { const next = new Set(old); if (!next.delete(id)) next.add(id); return next; });
  // A ticked row the tab hides is not sent. One the search hides is: people search, tick, and search for the next one.
  const chosen = of[state].filter((r) => ticked.has(r.issue_id));

  return (
    <>
      <div className="pf-filters dk-bar">
        <Switch label="Engagements" options={{ all: `All, ${rows.length}`, open: `Open, ${of.open.length}`, closed: `Closed, ${ended.length}` }} value={state} onChange={setState} />
      </div>
      {search}
      {of[state].length === 0 ? <p className="muted">None yet.</p> : (
        <div className="scroll-box" tabIndex={0} role="region" aria-label="Case studies">
          <table className="co-table dk-table cs-table">
            <thead><tr><th scope="col" aria-label="Tick" />{COLUMNS.map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.issue_id} onClick={(event) => { if (!(event.target as HTMLElement).closest("a, input")) void navigate(pagePath(r.company_id, r.issue_id).slice(1)); }}>
                  <td><input type="checkbox" aria-label={`Tick ${r.company}: ${goalText(r.engagement)}`} checked={ticked.has(r.issue_id)} onChange={() => toggle(r.issue_id)} /></td>
                  <td><a href={pagePath(r.company_id, r.issue_id)}>{r.company}</a></td>
                  <td className="dk-of dk-goal-cell">{goalText(r.engagement)}</td>
                  <td>{r.engagement.theme}</td>
                  <td>{r.engagement.result ? RESULTS[r.engagement.result] : r.engagement.step ? <StageDots stage={r.engagement.step} /> : "—"}</td>
                  <td className="dk-day">{dayMonth(r.updated)}</td>
                  <td>{r.version}</td>
                  <td className="dk-day">{releasedText(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <DownloadBar rows={shown} ticked={chosen} />
    </>
  );
}

/** The ticked case studies as one file; without a tick every released one in view. */
function DownloadBar({ rows, ticked }: { rows: ListedCaseStudy[]; ticked: ListedCaseStudy[] }) {
  const [withoutNames, setWithoutNames] = useState(false);
  const [format, setFormat] = useState<Format>("pptx");
  const items = collectionOf(rows, ticked, withoutNames);
  const block = collectionBlock(items, ticked.length > 0);
  const download = useMutation({ mutationFn: () => caseStudyApi.collection(items, format) });
  return (
    <div className="cs-collection">
      <label>Format
        <select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
          {FORMATS.map(([f, label]) => <option key={f} value={f}>{label}</option>)}
        </select>
      </label>
      <label className="cs-check"><input type="checkbox" checked={withoutNames} onChange={(e) => setWithoutNames(e.target.checked)} />Leave out company names</label>
      <button type="button" className="btn-primary" disabled={block !== null || download.isPending} aria-busy={download.isPending} aria-describedby="cs-reason" onClick={() => download.mutate()}>{ticked.length ? "Download collection" : "Download all"}</button>
      <p id="cs-reason" className="muted">{block ?? `${items.length} released ${items.length === 1 ? "case study" : "case studies"}.`}</p>
      {download.isError && <p className="error-text" role="alert">{errorDetail(download.error)}</p>}
    </div>
  );
}
