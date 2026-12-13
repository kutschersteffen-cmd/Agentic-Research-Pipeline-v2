import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PILLARS } from "../../lib/frameworks";
import { ratingWord } from "../../lib/frameworkAssess";
import { RATING_OF_CELL, barriersApi, cellHref, groupByPillar, type BarrierCriterion, type Barriers } from "../../lib/frameworkBarriers";
import { useMe } from "../../lib/reviewer";
import "../../styles/planAssessment.css";
import "../../styles/frameworkBarriers.css";

/** The framework's criteria by pillar, each with its rating per region, and for analysts the form that adds a criterion
 * (spec design-studio-part2, slice 10). `onOpenBundled` opens the older detail card of a bundled Climate transition criterion. */
export function FrameworkBarriers({ frameworkId, sectors, onOpenBundled }: { frameworkId: string; sectors: (view: Barriers) => string[]; onOpenBundled?: (code: string) => void }) {
  const me = useMe();
  const q = useQuery({ queryKey: ["framework-barriers", frameworkId], queryFn: () => barriersApi.get(frameworkId) });
  const canEdit = me?.role === "analyst" || me?.role === "approver";
  if (q.isError) return <p className="error-text" role="alert">{(q.error as Error).message}</p>;
  if (!q.data) return <p className="muted" role="status">Loading…</p>;
  const view = q.data;
  return (
    <>
      {canEdit && <AddCriterion frameworkId={frameworkId} sectors={sectors(view)} />}
      {groupByPillar(view.criteria).map((group) => (
        <section key={group.label} className="fb-group" aria-labelledby={`fb-${group.label}`}>
          <h2 id={`fb-${group.label}`}>{group.label}</h2>
          {group.rows.length === 0 ? <p className="muted">No criteria yet.</p> : (
            <div className="table-wrap">
              <table className="data-table fb-table">
                <thead>
                  <tr><th>Code</th><th>Criterion</th><th>Sector</th>{view.regions.map((r) => <th key={r}>{r}</th>)}</tr>
                </thead>
                <tbody>
                  {group.rows.map((c) => <CriterionRow key={c.code} c={c} view={view} frameworkId={frameworkId} onOpenBundled={onOpenBundled} />)}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ))}
    </>
  );
}

function CriterionRow({ c, view, frameworkId, onOpenBundled }: { c: BarrierCriterion; view: Barriers; frameworkId: string; onOpenBundled?: (code: string) => void }) {
  const me = useMe();
  const client = useQueryClient();
  const ratify = useMutation({ mutationFn: () => barriersApi.ratifyCriterion(view.project_id, c.code), onSuccess: () => client.invalidateQueries({ queryKey: ["framework-barriers", frameworkId] }) });
  const proposedBy = (c.proposed as { by?: string } | null)?.by;
  const canRatify = c.status === "proposed" && me?.role === "approver" && proposedBy !== me.user_id;
  return (
    <tr>
      <td className="mono">{c.status === "bundled" && onOpenBundled ? <button type="button" className="link-button" onClick={() => onOpenBundled(c.code)}>{c.code}</button> : c.code}</td>
      <td>
        {c.criterion}
        {c.status === "proposed" && <span className="proposed-tag fb-tag">To ratify</span>}
        {canRatify && <button type="button" className="secondary" disabled={ratify.isPending} onClick={() => ratify.mutate()}>Ratify</button>}
        {ratify.isError && <span className="error-text" role="alert">{(ratify.error as Error).message}</span>}
      </td>
      <td>{c.sector}</td>
      {view.regions.map((region) => <RegionCell key={region} code={c.code} region={region} cell={view.cells[c.code]?.[region]} frameworkId={frameworkId} />)}
    </tr>
  );
}

function RegionCell({ code, region, cell, frameworkId }: { code: string; region: string; cell: Barriers["cells"][string][string] | undefined; frameworkId: string }) {
  const rating = cell?.rating ? RATING_OF_CELL[cell.rating] ?? null : null;
  return (
    <td>
      <a className="fb-cell" href={cellHref(code, region, frameworkId)} aria-label={`${code}, ${region}: ${ratingWord(rating)}`}>
        <span className="pd" data-rating={rating ?? "none"} aria-hidden="true" />
        {ratingWord(rating)}
        {cell?.status === "proposed" && <span className="proposed-tag fb-tag">To ratify</span>}
      </a>
    </td>
  );
}

function AddCriterion({ frameworkId, sectors }: { frameworkId: string; sectors: string[] }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [pillar, setPillar] = useState<string>(PILLARS[0][0]);
  const [sector, setSector] = useState("");
  const [text, setText] = useState("");
  const add = useMutation({
    mutationFn: () => barriersApi.add(frameworkId, { pillar, sector: sector || sectors[0], criterion: text }),
    onSuccess: () => { setOpen(false); setText(""); return client.invalidateQueries({ queryKey: ["framework-barriers", frameworkId] }); },
  });
  if (!open) return <div className="toolbar"><button type="button" onClick={() => setOpen(true)}>Add criterion</button></div>;
  return (
    <form className="fb-form" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <label className="field-label">Pillar
        <select value={pillar} onChange={(e) => setPillar(e.target.value)}>{PILLARS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
      </label>
      <label className="field-label">Sector
        <select value={sector || sectors[0] || ""} onChange={(e) => setSector(e.target.value)}>{sectors.map((s) => <option key={s}>{s}</option>)}</select>
      </label>
      <label className="field-label">Criterion
        <input value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <button type="submit" className="primary" disabled={add.isPending || !text.trim()}>Save criterion</button>
      <button type="button" onClick={() => setOpen(false)}>Cancel</button>
      {add.isError && <p className="error-text" role="alert">{(add.error as Error).message}</p>}
    </form>
  );
}
