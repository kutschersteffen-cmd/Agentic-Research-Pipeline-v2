import { useThemeGraph } from "../../lib/useThemeGraph";
import { STEPS, overviewHref, stepHref, type Step } from "./address";
import { Activities, SourceTable, activitiesOf } from "./DescribeTheme";
import { ApprovedGraph } from "./GraphStep";
import { Failure, Loading, Pill, Section, StatusPill, StepPage, count } from "./parts";
import { byActivity, splitName } from "./SchemaStep";
import { refOf, useCompanyList, useCompanySources, useRatings, useSchema, useThemes, type CompanyRating, type ThemeState } from "./themeApi";

/** Everything about one theme on one page: where it stands, its graph, what a run looks for, the companies and their ratings, and the sources. */
export function OverviewPage({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const approved = theme.status === "approved";
  return (
    <StepPage title="Overview" theme={theme} intro={theme.description} actions={<a className="button-link" href={stepHref(theme.next_step, ref)}>Next step: {STEPS.find(([id]) => id === theme.next_step)?.[1]}</a>}>
      <Stand theme={theme} />
      {theme.boxes > 0 && <Section title="Graph"><ApprovedGraph of={ref} /></Section>}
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
    approved: `Approved${theme.approved_by ? ` by ${theme.approved_by}` : ""}`, in_review: `Submitted by ${theme.submitted_by}, waits for a second person`,
    sent_back: `Sent back: ${theme.reason ?? ""}`, draft: theme.boxes ? "Not submitted yet" : "Not started",
  }[theme.status];
  const rated = {
    approved: ratings.sent_at ? `Approved, ${count(ratings.sent_count, "company", "companies")} in the Argus project Themes` : "Approved, not sent to Argus yet",
    in_review: `Submitted by ${ratings.submitted_by}, waits for a second person`, sent_back: `Sent back: ${ratings.reason ?? ""}`, draft: theme.run_id ? "Not submitted yet" : "Not started",
  }[ratings.state];
  const text: Record<Step, string> = {
    graph: theme.build.state === "running" ? "ARP is building it" : theme.boxes ? `${count(theme.boxes, "box", "boxes")}, ${theme.boxes_open ? `${theme.boxes_open} to check` : "all checked"}` : "Not started",
    activities: signedOff,
    schema: schema.data ? `${count((schema.data.fields ?? []).length, "value", "values")}, version ${schema.data.version}` : approved ? "Not built yet" : "Not started",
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

const TIERS = ["High", "Medium", "Low", "None"] as const;
const DECISION: Record<string, string> = { open: "To decide", belongs: "Decided: belongs", left_out: "Left out" };

function Companies({ theme }: { theme: ThemeState }) {
  const ratings = useRatings(refOf(theme), theme.ratings.submission);
  const rows = ratings.data ?? [];
  const order = (r: CompanyRating) => TIERS.indexOf(r.rating);
  return (
    <Section title="Companies and ratings">
      <Failure of={ratings.error} />
      {ratings.isPending && <Loading />}
      {ratings.data && <p className="muted">{TIERS.map((t) => `${rows.filter((r) => r.rating === t).length} ${t}`).join(" · ")}</p>}
      {rows.length > 0 && (
        <div className="tb-table-wrap tb-ten">
          <table className="tb-table" aria-label="Companies and ratings">
            <thead><tr><th>Company</th><th>Activity</th><th className="tb-w-number">Rating</th><th className="tb-w-number">Confidence</th><th className="tb-w-status">State</th></tr></thead>
            <tbody>
              {[...rows].sort((a, b) => order(a) - order(b) || b.confidence - a.confidence).map((r) => (
                <tr key={r.company_id}>
                  <td>{r.name}</td><td>{r.activity}</td><td className="tb-number">{r.rating}</td><td className="tb-number">{r.confidence.toFixed(2)}</td>
                  <td>{r.correction ? <Pill tone="warn">Corrected</Pill> : r.decision === "open" ? <Pill tone="warn">To decide</Pill> : DECISION[r.decision ?? ""] ?? "Clear"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

/** The documents a person added, and those the boxes of the graph quote. */
function Sources({ theme }: { theme: ThemeState }) {
  const graph = useThemeGraph(theme.taxonomy_id, theme.version);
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
      {boxes.size === 0 && theme.sources.length === 0 && <p className="muted">No sources yet.</p>}
      {boxes.size > 0 && (
        <div className="tb-table-wrap">
          <table className="tb-table" aria-label="Sources of the graph">
            <thead><tr><th>Quoted in the graph</th><th>For</th></tr></thead>
            <tbody>
              {[...boxes].map(([title, { url, names }]) => (
                <tr key={title}><td>{url ? <a href={url} target="_blank" rel="noreferrer">{title}</a> : title}</td><td>{[...names].join(", ")}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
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
