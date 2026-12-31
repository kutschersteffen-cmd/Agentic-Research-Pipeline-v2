import { ScreenHead } from "../../components/ScreenHead";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  PROJECT, citationsOf, fmtPct, useCanRatify, workbench,
  type MatrixCell, type Pathway, type Rating,
} from "../../lib/transitionWorkbench";
import { useSourceViewer } from "./DocViewer";
import { RatingMark, StatusMark } from "./marks";
import { ResearchPane } from "./ResearchPane";
import { Icon } from "../../components/Icon";
import { apiMessage } from "../../lib/apiError";
import { useLeaveQuestion } from "../../lib/useLeaveQuestion";
import { NoAnswer, useNoAnswer } from "../../components/NoAnswer";

const KEYS = { matrix: ["transition", "matrix"], pathways: ["transition", "pathways"] } as const;

/** The full-window page of a change (`#/transitionBarrier/propose/<code>/<region>`, `#/transitionBarrier/pathways/<sector>`): research and drafting in one column;
 * a cited document opens in the context panel's Source tab. */
function FocusLayout({ above, title, kicker, children }: { above: { label: string; href: string }[]; title: string; kicker: string; children: React.ReactNode }) {
  return (
    <div className="page ti-page ti-focus scr-page ds-page">
      <ScreenHead reportTitle title={title} above={above} />
      <p className="page-what">{kicker}</p>
      <div className="ti-focus-main">{children}</div>
    </div>
  );
}


/** One barrier cell: find and upload sources, let the agent draft, read the cited figures, propose a rating and, as an approver, ratify it. */
export function CellWorkbench({ code, region }: { code: string; region: string }) {
  const qc = useQueryClient();
  const matrix = useQuery({ queryKey: [...KEYS.matrix, PROJECT], queryFn: () => workbench.matrix() });
  const history = useQuery({ queryKey: ["transition", "history", PROJECT, code, region], queryFn: () => workbench.cellHistory(code, region) });
  const cell = matrix.data?.cells[code]?.[region as MatrixCell["region"]];
  const crit = matrix.data?.criteria.find((c) => c.code === code);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["transition"] });
  };
  const cited = citationsOf(cell?.proposed?.approved_sources);
  const openSource = useSourceViewer(cited);
  return (
    <FocusLayout
      above={[{ label: "Transition Barriers", href: "#/transitionBarrier" }]}
      kicker={`${crit?.sector ?? ""} · ${region}`}
      title={`${code}${crit ? ` · ${crit.criterion}` : ""}`}
    >
      {matrix.isError && <p className="error-text" role="alert">{apiMessage(matrix.error)}</p>}
      {matrix.data && !cell && <p className="error-text" role="alert">No cell {code} / {region} in this project.</p>}
      {cell && (
        <>
          <div className="card ti-card ti-live">
            <div>
              <p className="ti-sub muted">Live rating</p>
              <p className="ti-figure" data-testid="live-rating"><RatingMark rating={cell.rating} /></p>
            </div>
            {!cell.proposed && <div><StatusMark status={cell.status} /></div>}
            {cell.proposed && (
              <div className="ti-await-box">
                <span className="proposed-tag ti-proposed-mark">✎ Proposed {cell.proposed.rating}</span>
                <span className="muted ti-sub">by {cell.proposed.by} · {cell.proposed.origin === "agent_draft" ? "agent draft" : "analyst"}</span>
              </div>
            )}
          </div>
          <div className="card ti-card">
            <h2>Cited figures</h2>
            {cited.length === 0 ? <p className="muted">No figure is cited yet. Search for sources below, or let the agent draft.</p> : (
              <ul className="ti-cited">
                {cited.map((c, i) => (
                  <li key={i}>
                    <button type="button" className="link-button" onClick={() => openSource({ ...c })}>“{c.quote || c.title}”</button>
                    <span className="muted ti-sub"> {c.title} · p. {c.page}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <ResearchPane
            agent={{ label: "Barrier Research Agent", run: (sid, ids) => workbench.research.draftBarrier(PROJECT, sid, ids, { criterion_code: code, region }) }}
            onDraft={refresh}
            onOpen={openSource}
          />
          <CellForm key={`${cell.rating}:${cell.proposed?.at ?? ""}`} cell={cell} code={code} region={region} onSaved={refresh} />
          <History entries={history.data} />
        </>
      )}
    </FocusLayout>
  );
}

/** Sends a change and calls `onSaved` when it was stored. A save that gets no answer for 30 seconds says so and may be sent again; an error shows only once no send waits. */
function useAct(onSaved: () => void) {
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(0);
  const { late, press } = useNoAnswer(waiting > 0);
  const act = (f: () => Promise<unknown>) => {
    setError("");
    press();
    setWaiting((n) => n + 1);
    f().then(onSaved, (e: Error) => setError(apiMessage(e))).finally(() => setWaiting((n) => n - 1));
  };
  return { act, error: waiting === 0 ? error : "", setError, late };
}

function CellForm({ cell, code, region, onSaved }: { cell: MatrixCell; code: string; region: string; onSaved: () => void }) {
  const start = cell.proposed ?? cell;
  const [rating, setRating] = useState<Rating>((start.rating as Rating) ?? cell.rating);
  const [confidence, setConfidence] = useState(start.confidence ?? "medium");
  const [evidence, setEvidence] = useState(start.evidence ?? "");
  const [rationale, setRationale] = useState(start.rationale ?? "");
  const { act, error, late } = useAct(onSaved);
  const canRatify = useCanRatify();
  const changed = rating !== ((start.rating as Rating) ?? cell.rating) || confidence !== (start.confidence ?? "medium") || evidence !== (start.evidence ?? "") || rationale !== (start.rationale ?? "");
  const { question } = useLeaveQuestion(changed, () => {});
  return (
    <section className="card ti-card" aria-labelledby="ti-assess">
      {question}
      <h2 id="ti-assess">Analyst assessment</h2>
      <fieldset className="ti-ratings">
        <legend>Feasibility rating</legend>
        {(["H", "M", "L"] as Rating[]).map((r) => (
          <label key={r} className={rating === r ? "ti-radio on" : "ti-radio"}>
            <input type="radio" name="rating" value={r} checked={rating === r} onChange={() => setRating(r)} /> <RatingMark rating={r} />
          </label>
        ))}
      </fieldset>
      <label>Confidence{" "}
        <select value={confidence} onChange={(e) => setConfidence(e.target.value)}>
          <option value="high">high</option><option value="medium">medium</option><option value="low">low</option>
        </select>
      </label>
      <label className="ti-field">Evidence narrative<textarea rows={3} value={evidence} onChange={(e) => setEvidence(e.target.value)} /></label>
      <label className="ti-field">Rationale<textarea rows={2} value={rationale} onChange={(e) => setRationale(e.target.value)} /></label>
      <div className="toolbar">
        <button type="button" onClick={() => act(() => workbench.proposeCell(code, region, { rating, confidence, evidence: evidence || null, rationale: rationale || null }))}><Icon name="Save" />Save as proposal</button>
        {cell.proposed && canRatify && <button type="button" className="secondary" onClick={() => act(() => workbench.ratifyCell(code, region))}>Ratify ✎ Proposed {cell.proposed.rating}</button>}
        {cell.proposed && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {late && <NoAnswer list="#/transitionBarrier" />}
    </section>
  );
}

const ORIGIN_LABEL: Record<string, string> = { bundled: "Bundled", agent_draft: "Agent Draft", analyst_assessment: "Analyst Proposal", ratified: "Ratified" };

function History({ entries }: { entries: { origin: string; value: Record<string, unknown> | null; by: string | null; at: string; rationale: string | null }[] | undefined }) {
  if (!entries) return null;
  return (
    <section className="card ti-card" aria-labelledby="ti-hist">
      <h2 id="ti-hist">Audit history</h2>
      <ol className="ti-history">
        {entries.map((h, i) => (
          <li key={i}>
            <span className={`ti-origin ti-origin-${h.origin}`}>{ORIGIN_LABEL[h.origin] ?? h.origin}</span>
            {h.value && "rating" in h.value && <RatingMark rating={h.value.rating as Rating} />}
            {h.value && "low_carbon_capex_pct" in h.value && <span className="mono">{fmtPct(h.value.low_carbon_capex_pct as number)}</span>}
            <span className="muted ti-sub">{h.by ?? "bundled data"}{h.at ? ` · ${h.at.slice(0, 16).replace("T", " ")}` : ""}{h.rationale ? ` · ${h.rationale}` : ""}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** One sector's benchmark: the same steps, for the low-carbon capex share. */
export function SectorWorkbench({ sector }: { sector: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: KEYS.pathways, queryFn: workbench.pathways });
  const p = q.data?.find((x) => x.sector === sector);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["transition"] });
  const cited = citationsOf(p?.proposed?.approved_sources);
  const openSource = useSourceViewer(cited);
  return (
    <FocusLayout
      above={[{ label: "Transition Barriers", href: "#/transitionBarrier?tab=pathways" }]}
      kicker="Sector pathway and benchmark"
      title={sector}
    >
      {q.isError && <p className="error-text" role="alert">{apiMessage(q.error)}</p>}
      {q.data && !p && <p className="error-text" role="alert">No pathway for {sector}.</p>}
      {p && (
        <>
          <div className="card ti-card ti-live">
            <div><p className="ti-sub muted">Live low-carbon capex benchmark</p><p className="ti-figure">{fmtPct(p.low_carbon_capex_pct)}</p></div>
            {!p.proposed && <div><StatusMark status={p.status} /></div>}
            {p.proposed && <div className="ti-await-box"><span className="proposed-tag ti-proposed-mark">✎ Proposed {fmtPct(p.proposed.low_carbon_capex_pct)}</span><span className="muted ti-sub">by {p.proposed.by}</span></div>}
          </div>
          {cited.length > 0 && (
            <div className="card ti-card">
              <h2>Cited figures</h2>
              <ul className="ti-cited">
                {cited.map((c, i) => <li key={i}><button type="button" className="link-button" onClick={() => openSource({ ...c })}>“{c.quote || c.title}”</button><span className="muted ti-sub"> {c.title} · p. {c.page}</span></li>)}
              </ul>
            </div>
          )}
          <ResearchPane agent={{ label: "Pathway Research Agent", run: (sid, ids) => workbench.research.draftBenchmark(PROJECT, sid, ids, sector) }} onDraft={refresh} onOpen={openSource} />
          <PathwayForm key={`${p.low_carbon_capex_pct}:${p.proposed?.at ?? ""}`} p={p} onSaved={refresh} />
          <div className="card ti-card">
            <h2>Benchmark detail</h2>
            <h3>Redlines</h3>
            {p.redlines.length ? <ul>{p.redlines.map((r) => <li key={r.id}>{r.label} <span className="mono muted">{r.fact}</span></li>)}</ul> : <p className="muted">None.</p>}
            <h3>R&amp;D tests</h3>
            {p.rd_tests.length ? <ul>{p.rd_tests.map((t) => <li key={t.id}>{t.label} <span className="mono">{t.value}%</span></li>)}</ul> : <p className="muted">None.</p>}
            <h3>Delivery KPIs</h3>
            {p.delivery_kpis.length ? <ul>{p.delivery_kpis.map((k) => <li key={k.id}>{k.label} <span className="mono muted">{k.points.map((x) => `${x.year ?? "—"}: ${x.value}`).join(" · ")}</span></li>)}</ul> : <p className="muted">None.</p>}
          </div>
        </>
      )}
    </FocusLayout>
  );
}

function PathwayForm({ p, onSaved }: { p: Pathway; onSaved: () => void }) {
  const [capex, setCapex] = useState(String(p.proposed?.low_carbon_capex_pct ?? p.low_carbon_capex_pct));
  const { act, error, setError, late } = useAct(onSaved);
  const canRatify = useCanRatify();
  const { question } = useLeaveQuestion(capex !== String(p.proposed?.low_carbon_capex_pct ?? p.low_carbon_capex_pct), () => {});
  useEffect(() => setError(""), [p, setError]);
  const n = Number(capex);
  return (
    <section className="card ti-card" aria-labelledby="ti-bench">
      {question}
      <h2 id="ti-bench">Benchmark editor</h2>
      <label>Low-carbon capex benchmark (%){" "}<input inputMode="decimal" value={capex} onChange={(e) => setCapex(e.target.value)} className="ti-num" /></label>
      <div className="toolbar">
        <button type="button" disabled={!(capex.trim() && Number.isFinite(n))} onClick={() => act(() => workbench.proposePathway(p.sector, { low_carbon_capex_pct: n }))}><Icon name="Save" />Save as proposal</button>
        {p.proposed && canRatify && <button type="button" className="secondary" onClick={() => act(() => workbench.ratifyPathway(p.sector))}>Ratify ✎ Proposed</button>}
        {p.proposed && !canRatify && <span className="muted">An approver ratifies the proposal.</span>}
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
      {late && <NoAnswer list="#/transitionBarrier" />}
    </section>
  );
}

