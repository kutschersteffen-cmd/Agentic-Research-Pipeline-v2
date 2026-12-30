import { errorDetail } from "../../lib/themeLayers";
import { useThemeGraph } from "../../lib/useThemeGraph";
import { STEPS, overviewHref, stepHref, type Step } from "./address";
import { Activities, SourceTable, activitiesOf } from "./DescribeTheme";
import { GraphWithPanel } from "./GraphStep";
import { Failure, ListWindow, Loading, Note, Section, StatusPill, StepPage, count } from "./parts";
import { RatingCells, RatingHeads, ReviewTag, TIERS, ratingCounts } from "./RatingCells";
import { byActivity, splitName } from "./SchemaStep";
import { aboutOf, nextStepOf, refOf, useCompanyList, useCompanySources, useRatings, useSchema, useThemes, type CompanyRating, type ThemeState } from "./themeApi";

/** Everything about one theme on one page: where it stands, its graph, what a run looks for, the companies and their ratings, and the sources. */
export function OverviewPage({ theme }: { theme: ThemeState | null }) {
  if (!theme) {
    return (
      <StepPage title="Overview" >
        <Note action={<a className="button-link" href="#/rdLab">Go to Themes &amp; Radar</a>}>Choose a theme by its name to see its overview.</Note>
      </StepPage>
    );
  }
  const ref = refOf(theme);
  const approved = theme.status === "approved";
  return (
    <StepPage title="Overview" theme={theme} intro={aboutOf(theme)} actions={<a className="button-link" href={stepHref(nextStepOf(theme), ref)}>Next step: {STEPS.find(([id]) => id === nextStepOf(theme))?.[1]}</a>}>
      <Stand theme={theme} />
      {theme.boxes > 0 && <Section title="Graph"><GraphWithPanel of={ref} /></Section>}
      <Section title="What belongs to it and what does not"><Activities rows={activitiesOf(theme)} /></Section>
      {approved && <SchemaPart theme={theme} />}
      {approved && theme.run_id && <Companies theme={theme} />}
      <Sources theme={theme} />
      <Versions theme={theme} />
    </StepPage>
  );
}

function Stand({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const schema = useSchema(ref);
  const list = useCompanyList(ref);
  const sources = useCompanySources();
  const { ratings } = theme;
  const approved = theme.status === "approved";
  const chosen = sources.data?.find((s) => s.source_id === list.data?.scope?.source_id)?.name;
  const signedOff = {
    approved: `Approved${theme.approved_by ? ` by ${theme.approved_by}` : ""}`, in_review: `Submitted by ${theme.submitted_by}, waits for approval`,
    sent_back: `Sent back: ${theme.reason ?? ""}`, draft: theme.boxes ? "Not submitted yet" : "Not started",
  }[theme.status];
  const rated = {
    approved: ratings.sent_at ? `Approved, ${count(ratings.sent_count, "company", "companies")} in the Argus project Themes` : "Approved, not sent to Argus yet",
    in_review: `Submitted by ${ratings.submitted_by}, waits for approval`, sent_back: `Sent back: ${ratings.reason ?? ""}`, draft: theme.run_id ? "Not submitted yet" : "Not started",
  }[ratings.state];
  const text: Record<Step, string> = {
    graph: theme.build.state === "running" ? "ARP is building it" : theme.boxes ? `${count(theme.boxes, "box", "boxes")}, ${theme.boxes_open ? `${theme.boxes_open} to check` : "all checked"}` : "Not started",
    activities: signedOff,
    schema: schema.data ? `${count((schema.data.fields ?? []).length, "value", "values")}, version ${schema.data.version}` : schema.isError ? "Could not be loaded" : approved ? "Not built yet" : "Not started",
    companies: !approved ? "Not started" : [chosen && list.data ? `${chosen}, ${count(list.data.rows.length, "company", "companies")}` : "", theme.run_id ? `${ratings.rated} rated` : "no run yet", ratings.unclear ? `${ratings.unclear} to decide` : ""].filter(Boolean).join(", "),
    results: rated,
  };
  return (
    <div className="tb-table-wrap">
      <table className="tb-table" aria-label="Where it stands">
        <thead><tr><th className="tb-w-status">Step</th><th>Where it stands</th></tr></thead>
        <tbody>{STEPS.map(([step, label]) => <tr key={step}><td><a href={stepHref(step, ref)}>{label}</a></td><td>{text[step]}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

function SchemaPart({ theme }: { theme: ThemeState }) {
  const schema = useSchema(refOf(theme));
  const capital = (s: string) => s.replace(/^./, (c) => c.toUpperCase());
  return (
    <Section title="What a run looks for">
      <Failure of={schema.error} />
      {schema.isPending && <Loading />}
      {schema.data === null && <p className="muted">There is no schema yet.</p>}
      {byActivity(schema.data?.fields ?? []).map(([activity, fields]) => (
        <p key={activity}><strong>{activity}:</strong> {fields.map((f) => capital(splitName(f)[1])).join(", ")}</p>
      ))}
    </Section>
  );
}

function Companies({ theme }: { theme: ThemeState }) {
  const ratings = useRatings(refOf(theme), theme.ratings.submission);
  const rows = ratings.data ?? [];
  const order = (r: CompanyRating) => (TIERS as readonly string[]).indexOf(r.rating); // Unclear is no tier of TIERS: -1, so it stands first
  const sorted = [...rows].sort((a, b) => order(a) - order(b) || b.confidence - a.confidence);
  return (
    <Section title="Companies and ratings">
      <Failure of={ratings.error} />
      {ratings.isPending && <Loading />}
      {rows.length > 0 && <p className="muted">{ratingCounts(rows)}</p>}
      {rows.length > 0 && (
        <ListWindow rows={sorted} name={(r) => r.name} find="Find a company">{(shown) => (
          <table className="tb-table phone-rows" aria-label="Companies and ratings">
            <thead><tr><th>Company</th><th>Activity</th><RatingHeads /><th className="tb-w-review">Review</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.company_id}>
                  <td>{r.name}</td><td>{r.activity}</td><RatingCells of={r} /><td><ReviewTag of={r} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</ListWindow>
      )}
    </Section>
  );
}

/** The documents a person added, and those the boxes of the graph quote. */
function Sources({ theme }: { theme: ThemeState }) {
  const graph = useThemeGraph(theme.taxonomy_id, theme.version);
  const failed = graph.isError && errorDetail(graph.error) !== "no graph";
  const boxes = new Map<string, { url: string | null; names: Set<string> }>();
  for (const n of graph.data?.nodes ?? []) {
    if (n.kind === "Theme" || n.status === "rejected") continue;
    for (const s of n.sources) {
      const known = boxes.get(s.title) ?? { url: s.url ?? null, names: new Set<string>() };
      boxes.set(s.title, { ...known, names: known.names.add(n.name) });
    }
  }
  return (
    <Section title="Sources">
      {theme.sources.length > 0 && <SourceTable label="Added documents" rows={theme.sources} />}
      {failed && <Failure of={graph.error} />}
      {!failed && boxes.size === 0 && theme.sources.length === 0 && <p className="muted">No sources yet.</p>}
      {boxes.size > 0 && (
        <ListWindow rows={[...boxes]} name={([title, { names }]) => `${title} ${[...names].join(" ")}`} find="Find a source">{(shown) => (
          <table className="tb-table" aria-label="Sources of the graph">
            <thead><tr><th>Quoted in the graph</th><th>For</th></tr></thead>
            <tbody>
              {shown.map(([title, { url, names }]) => (
                <tr key={title}><td>{url ? <a href={url} target="_blank" rel="noreferrer">{title}</a> : title}</td><td>{[...names].join(", ")}</td></tr>
              ))}
            </tbody>
          </table>
        )}</ListWindow>
      )}
    </Section>
  );
}

function Versions({ theme }: { theme: ThemeState }) {
  const others = (useThemes().data ?? []).filter((t) => t.taxonomy_id === theme.taxonomy_id && t.version !== theme.version);
  if (others.length === 0) return null;
  return (
    <Section title="Other versions">
      {others.map((t) => <p key={t.version}><a href={overviewHref(refOf(t))}>Version {t.version}</a> <StatusPill theme={t} /> {t.next_text}</p>)}
    </Section>
  );
}
