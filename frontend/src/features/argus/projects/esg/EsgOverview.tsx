import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { errorDetail } from "../../../../lib/barrier";
import { matrixQuery, projectApi, projectHref, projectKeys, runPlanQuery } from "../../../../lib/argusProjects";
import { when } from "../../../../lib/runs";
import type { Project, ProjectMatrix, ProjectSummary } from "../../../../types";
import { Figure } from "../ProjectOverview";
import { SearchList } from "../SearchList";
import { StartRun } from "../StartRun";
import { useCanEdit } from "../useCanEdit";
import { tally, type Cell, type Tally } from "../compare";

const KINDS: [keyof Tally, kind: string, label: string][] = [
  ["approved", "approved", "Approved"], ["notDisclosed", "none", "Not disclosed"], ["needsYou", "open", "Needs you"], ["unreviewed", "unreviewed", "Not reviewed"],
];

interface Bar { id: string; name: string; href: string; tally: Tally; total: number }

/** A bar per company or per indicator, the ones with most open values first. */
function barsOf(project: Project, matrix: ProjectMatrix, year: number | null, by: "company" | "indicator"): Bar[] {
  const results = projectHref(project.project_id, "results");
  const cells = matrix.cells.filter((c) => c.year === year);
  const byId = new Map<string, Cell[]>();
  for (const c of cells) {
    const id = by === "company" ? c.company_id : c.field_id;
    byId.set(id, [...(byId.get(id) ?? []), c]);
  }
  const tallyOf = (id: string) => tally(byId.get(id) ?? []);
  const bars = by === "company"
    ? matrix.companies.map((c) => ({ id: c.company_id, name: c.name, href: `${results}/${c.company_id}`, tally: tallyOf(c.company_id), total: matrix.fields.length }))
    : matrix.fields.map((f) => ({ id: f.field_id, name: f.name, href: `${results}?field=${encodeURIComponent(f.field_id)}`, tally: tallyOf(f.field_id), total: matrix.companies.length }));
  return bars.sort((a, b) => b.tally.needsYou - a.tally.needsYou || b.tally.approved - a.tally.approved);
}

function FieldBars({ bars, label }: { bars: Bar[]; label: string }) {
  return (
    <SearchList label={label} items={bars} text={(b) => b.name}>
      {(shown) => (
        <ul className="aprj-stacks">
          {shown.map((b) => (
            <li key={b.id}>
              <a href={b.href}>{b.name}</a>
              <span className="aprj-stack" role="img" aria-label={KINDS.map(([key, , kind]) => `${kind} ${b.tally[key]}`).join(", ")}>
                {KINDS.map(([key, kind]) => b.tally[key] > 0 && <i key={key} data-kind={kind} style={{ width: `${(100 * b.tally[key]) / b.total}%` }} />)}
              </span>
              <span className="mono aprj-dim">{b.tally.needsYou > 0 ? `${b.tally.needsYou} open` : ""}</span>
            </li>
          ))}
        </ul>
      )}
    </SearchList>
  );
}

function Legend() {
  return <p className="aprj-legend">{KINDS.map(([key, kind, label]) => <span key={key}><i data-kind={kind} aria-hidden="true" />{label}</span>)}<span><i aria-hidden="true" />Not read</span></p>;
}

function Step({ name, what, action }: { name: string; what: string; action?: ReactNode }) {
  return <li><span className="aprj-step-name"><strong>{name}</strong><small>{what}</small></span>{action}</li>;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** What a person can do now: decide open values, read new reports, hand over what is decided. */
function NextSteps({ project, openReview, decided, year }: { project: Project; openReview: number; decided: number; year: number | null }) {
  const canEdit = useCanEdit();
  const fresh = useQuery(runPlanQuery(project.project_id)).data?.scopes.new.companies.length ?? 0;
  const id = project.project_id;
  return (
    <section aria-labelledby="aprj-next">
      <h2 id="aprj-next" className="aprj-sub">Next steps</h2>
      <ul className="aprj-next">
        {openReview > 0 && <Step name={`Review ${plural(openReview, "value", "values")}`} what="Of all years" action={<a className="button-link" href={projectHref(id, "review")}>Open Review</a>} />}
        {fresh > 0 && <Step name={`${plural(fresh, "company has", "companies have")} a new report`} what="The next run reads it" />}
        {decided > 0 && canEdit && <Step name="Hand over the dataset" what={`Possible now for the ${plural(decided, "decided field", "decided fields")} of ${year}`} action={<a className="btn-ghost" href={projectHref(id, "results/handover")}>Open hand-over</a>} />}
        {openReview === 0 && fresh === 0 && !(decided > 0 && canEdit) && <Step name="Nothing to do" what="No value waits for a person" />}
      </ul>
    </section>
  );
}

/** The overview of ESG and of projects people added, once there are values: how far one reporting year is, and where review is missing. */
export function EsgOverview({ project, summary }: { project: Project; summary: ProjectSummary }) {
  const id = project.project_id;
  const matrix = useQuery({ ...matrixQuery(id), enabled: !!project.schema_ref });
  const versions = useQuery({ queryKey: projectKeys.datasets(id), queryFn: () => projectApi.datasets(id), staleTime: 0 });
  const [picked, setPicked] = useState<number | null>(null);
  const [by, setBy] = useState<"company" | "indicator">("company");
  const data = matrix.data;
  const year = picked ?? data?.default_year ?? null;
  const bars = useMemo(() => (data ? barsOf(project, data, year, by) : []), [project, data, year, by]);
  if (!project.schema_ref) return <div className="aprj-body"><div className="page-sub"><div className="scr-actions"><StartRun project={project} /></div></div></div>;
  if (matrix.isError) return <p className="error-text" role="alert">The values could not be loaded: {errorDetail(matrix.error)}</p>;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  const cells = data.cells.filter((c) => c.year === year);
  const total = tally(cells);
  const decided = total.approved + total.notDisclosed;
  const last = versions.data?.[0];
  return (
    <div className="aprj-body">
      <div className="page-sub">
        {year !== null && (
          <label className="aprj-sector">
            <span className="muted">Year</span>
            <select value={year} onChange={(e) => setPicked(Number(e.target.value))}>{data.years.map((y) => <option key={y} value={y}>{y}</option>)}</select>
          </label>
        )}
        <div className="scr-actions"><StartRun project={project} /></div>
      </div>
      <dl className="aprj-figures" aria-label="Key figures">
        <Figure label="Companies read" value={`${new Set(cells.map((c) => c.company_id)).size} of ${data.companies.length}`} />
        <Figure label="Fields decided" value={`${decided.toLocaleString("en-US")} of ${(data.companies.length * data.fields.length).toLocaleString("en-US")}`} />
        <Figure label="Fields needing you" value={total.needsYou.toLocaleString("en-US")} href={projectHref(id, "review")} need={total.needsYou > 0} />
        <Figure label="Last dataset" value={last ? `Version ${last.version}, ${when(last.created_at)}` : versions.isSuccess ? "None" : "–"} href={projectHref(id, "results/handover")} />
      </dl>
      <section aria-labelledby="aprj-fields">
        <div className="aprj-results-head">
          <h2 id="aprj-fields" className="aprj-sub">Fields per {by}, {year}</h2>
          <div className="wb-chips" role="group" aria-label="Bars">
            <button type="button" className="wb-chip-button" aria-pressed={by === "company"} onClick={() => setBy("company")}>By company</button>
            <button type="button" className="wb-chip-button" aria-pressed={by === "indicator"} onClick={() => setBy("indicator")}>By indicator</button>
          </div>
        </div>
        <FieldBars key={by} bars={bars} label={by === "company" ? "Companies" : "Indicators"} />
        <Legend />
      </section>
      <NextSteps project={project} openReview={summary.open_review} decided={decided} year={year} />
    </div>
  );
}
