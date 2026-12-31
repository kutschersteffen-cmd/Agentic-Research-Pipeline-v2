import { useQuery } from "@tanstack/react-query";
import { SourcePanel } from "../../../components/SourcePanel";
import { typedApi, unwrap } from "../../../api/typedClient";
import { factCitation, workbench, type CompanyDetail, type EvidenceAudit } from "../../../lib/transitionWorkbench";
import { RATING_WORD } from "../../../lib/barrier";
import { filled, sameInAll } from "../../../lib/columns";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import type { OpenSource } from "./CompanyPage";
import { issuerRefOf } from "./companyQueries";
import { PlanAlignment } from "./PlanAlignment";
import { apiMessage } from "../../../lib/apiError";

type Indicator = CompanyDetail["walk_talk_indicators"][number];
const PILLARS = ["target", "governance", "strategy", "tracking"];
const title = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** The newest project whose assessment has the company: its detail, or null when none does. */
async function newestAssessment(ref: string): Promise<{ project: string; detail: CompanyDetail } | null> {
  const projects = unwrap(await typedApi.GET("/api/transition-projects")) as unknown as { project_id: string }[];
  for (const p of [...projects].reverse()) {
    const r = await typedApi.GET("/api/transition-projects/{project_id}/companies/{ref}/detail", { params: { path: { project_id: p.project_id, ref } } });
    if (r.response.ok) return { project: p.project_id, detail: r.data as unknown as CompanyDetail };
  }
  return null;
}

function answerText(a: unknown): string {
  if (a == null || a === "") return "—";
  if (typeof a === "boolean") return a ? "Yes" : "No";
  if (typeof a === "number") return a.toLocaleString("en-US", { maximumFractionDigits: 2 });
  return typeof a === "object" ? JSON.stringify(a) : String(a);
}

/** What the panel's `Source` tab shows for one indicator: the cited page, or why there is none. */
function IndicatorSource({ evidence, onClose }: { evidence: EvidenceAudit["indicators"][number]["evidence"] | undefined; onClose: () => void }) {
  const cite = factCitation(evidence ?? null);
  if (!cite) return <p className="muted">No source page is recorded for this value.</p>;
  return <SourcePanel inPanel source={{ title: cite.title, src: cite.url ?? "", quote: cite.quote, page: cite.page }} onClose={onClose} />;
}

function Indicators({ rows, evidence, openSource }: { rows: Indicator[]; evidence: Map<string, EvidenceAudit["indicators"][number]["evidence"]>; openSource: OpenSource }) {
  const { shown, search } = useListSearch(rows, (r) => `${r.question ?? ""} ${r.identifier ?? ""} ${r.category} ${r.classification ?? ""} ${answerText(r.answer)}`, "Search indicators");
  const pillars = [...new Set(shown.map((r) => r.category))].sort((a, b) => (PILLARS.indexOf(a) + 1 || 99) - (PILLARS.indexOf(b) + 1 || 99));
  // A column with one value for all, or none, is a sentence above the list.
  const kind = sameInAll(rows, (r) => r.classification);
  const has = filled(rows, { kind: (r) => r.classification !== kind && r.classification, score: (r) => (r as { score?: unknown }).score });
  return (
    <>
      {search}
      {kind && <p className="muted">All {rows.length} indicators measure {kind}.</p>}
      <div className="scroll-box scroll-groups" role="region" aria-label="Indicators" tabIndex={0}>{pillars.map((p) => (
        <div key={p}>
          <h3>{title(p)}</h3>
          <table className="co-table phone-rows">
            <caption className="visually-hidden">{title(p)} indicators</caption>
            <thead><tr><th scope="col">Indicator</th><th scope="col">Value</th>{has.has("kind") && <th scope="col">Walk/talk</th>}{has.has("score") && <th scope="col">Score</th>}<th scope="col">Source</th></tr></thead>
            <tbody>
              {shown.filter((r) => r.category === p).map((r) => {
                const cited = evidence.get(r.id);
                const open = () => openSource({ title: r.question || r.identifier || r.id, detail: r.identifier ?? undefined, node: (close) => <IndicatorSource evidence={cited} onClose={close} /> });
                return (
                  <tr key={r.id} onClick={open}>
                    <td><button type="button" className="link-button" onClick={(e) => { e.stopPropagation(); open(); }}>{r.question || r.identifier || r.id}</button></td>
                    <td className="mono" data-label="Value">{answerText(r.answer)}</td>
                    {has.has("kind") && <td data-label="Walk/talk">{r.classification ?? "—"}</td>}
                    {has.has("score") && <td className="mono" data-label="Score">{answerText((r as { score?: unknown }).score)}</td>}
                    <td className="mono" data-label="Source">{cited?.page ? `p. ${cited.page}` : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ))}</div>
    </>
  );
}

function Barriers({ project, sector }: { project: string; sector: string | null }) {
  const matrix = useQuery({ queryKey: ["transition", "matrix", project], queryFn: () => workbench.matrix(project), staleTime: 60_000 });
  const rows = (matrix.data?.criteria ?? []).filter((c) => c.sector === sector);
  if (matrix.isError) return <p className="error-text" role="alert">{apiMessage(matrix.error)}</p>;
  if (!matrix.data || rows.length === 0) return <p className={matrix.isPending ? "muted loading" : "muted"}>{matrix.isPending ? "Loading…" : "No sector barriers for this sector."}</p>;
  const regions = matrix.data.regions;
  return (
    <div className="co-scroll" role="region" aria-label="How feasible the transition is in each region" tabIndex={0}><table className="co-table phone-rows">
      <caption className="co-caption">How feasible the transition is in each region</caption>
      <thead><tr><th scope="col">Criterion</th><th scope="col">Pillar</th>{regions.map((r) => <th key={r} scope="col">{r}</th>)}<th scope="col">Status</th></tr></thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.code}>
            <td>{c.criterion}</td>
            <td data-label="Pillar">{c.category}</td>
            {regions.map((r) => { const rating = matrix.data.cells[c.code]?.[r]?.rating; return <td key={r} data-label={r}>{rating ? RATING_WORD[rating] : "—"}</td>; })}
            <td data-label="Status">{c.status}</td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

/** The Transition tab: the plan indicators by pillar and the sector's barriers, from the newest transition assessment that has the company. */
export function CompanyTransition({ head, openSource }: { head: S["LedgerHead"]; openSource: OpenSource }) {
  const ref = issuerRefOf(head);
  const found = useQuery({ queryKey: ["transition", "company", ref], queryFn: () => newestAssessment(ref), staleTime: 60_000 });
  const project = found.data?.project;
  // The sources are an extra: an audit that fails leaves the Source column empty.
  const audit = useQuery({
    queryKey: ["transition", "evidence", project, ref], enabled: !!project, retry: false, staleTime: 60_000,
    queryFn: async () => unwrap(await typedApi.GET("/api/transition-projects/{project_id}/companies/{ref}/evidence-audit", { params: { path: { project_id: project!, ref } } })) as unknown as EvidenceAudit,
  });
  const evidence = new Map((audit.data?.indicators ?? []).map((i) => [i.id, i.evidence]));
  const detail = found.data?.detail;
  const none = found.isSuccess && !found.data;
  return (
    <>
      <section className="wb-section">
        <h2>Indicators</h2>
        {found.isError && <p className="error-text" role="alert">{apiMessage(found.error)}</p>}
        {found.isPending && <p className="muted loading" role="status">Loading…</p>}
        {none && <p className="muted">No transition assessment yet.</p>}
        {detail && <Indicators rows={detail.walk_talk_indicators} evidence={evidence} openSource={openSource} />}
      </section>
      <section className="wb-section">
        <h2>Sector barriers</h2>
        {none && <p className="muted">No transition assessment yet.</p>}
        {project && detail && <Barriers project={project} sector={detail.sector} />}
      </section>
      <PlanAlignment head={head} openSource={openSource} />
    </>
  );
}
