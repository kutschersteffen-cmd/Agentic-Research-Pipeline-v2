import "../styles/taxonomyStepper.css";
import { useEffect, useState, type KeyboardEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { ConfirmSignedIn } from "../components/ConfirmSignedIn";
import { ScreenHead } from "../components/ScreenHead";
import { TaxonomyStepActivities } from "../components/TaxonomyStepActivities";
import { TaxonomyStepSchema } from "../components/TaxonomyStepSchema";
import { taxonomySchemaQuery } from "../lib/taxonomySchemaQuery";
import { errorDetail } from "../lib/themeLayers";
import { graphUrl } from "../lib/themeGraphView";
import { taxonomySteps, type StepId } from "../lib/taxonomySteps";
import type { ActivityDefinition, Taxonomy } from "../types";
import { GraphTabs, hasNoGraph, NoGraph, queueSize, useThemeGraph } from "./ThemeGraph";

const IDS: StepId[] = ["activities", "graph", "ratify", "schema"];
const stepHref = (id: string, step: StepId) => `#/taxonomy/theme/${encodeURIComponent(id)}/${step}`;

interface Props {
  taxonomyId: string;
  /** The `<step>` of `#/taxonomy/theme/<id>/<step>`; anything but the four step ids acts as none. */
  step?: string;
  onUseInTheme?: (taxonomyId: string) => void;
}

/** One page per theme (spec rd-lab-stepper): activities, graph, ratify, schema, in the order the server allows them. */
export function TaxonomyStepper({ taxonomyId, step, onUseInTheme }: Props) {
  const versions = useQuery({ queryKey: ["taxonomy-versions", taxonomyId], queryFn: () => api.listTaxonomyVersions(taxonomyId) });
  if (versions.isError) return <div className="page scr-page"><p className="error-text" role="alert">The theme could not be loaded: {errorDetail(versions.error)}</p></div>;
  if (!versions.data?.versions.length) return <div className="page scr-page"><p className="muted" role="status">Loading the theme…</p></div>;
  return <Stepper taxonomyId={taxonomyId} versions={versions.data.versions} step={step} onUseInTheme={onUseInTheme} />;
}

function Stepper({ taxonomyId, versions, step, onUseInTheme }: Props & { versions: Taxonomy[] }) {
  const client = useQueryClient();
  const latest = versions.reduce((a, b) => (b.version > a.version ? b : a));
  const ratified = versions.filter((v) => v.status === "ratified").reduce<Taxonomy | null>((a, b) => (!a || b.version > a.version ? b : a), null);
  const graph = useThemeGraph(taxonomyId, latest.version);
  const schema = useQuery(taxonomySchemaQuery(ratified ?? latest));
  const { steps, current } = taxonomySteps({
    versions,
    graph: graph.data ?? null,
    schema: !ratified ? undefined : schema.data && { release_flag: !!schema.data.release_flag },
  });
  const selected = IDS.find((id) => id === step) ?? current;
  const [activities, setActivities] = useState<ActivityDefinition[]>(latest.theme.activities);
  useEffect(() => setActivities(latest.theme.activities), [latest.version, latest.status]);

  const go = (id: StepId) => { window.location.hash = stepHref(taxonomyId, id); };
  const refresh = () => client.invalidateQueries({ queryKey: ["taxonomy-versions", taxonomyId] });
  function onKey(e: KeyboardEvent, index: number) {
    const last = IDS.length - 1;
    const to = { ArrowRight: index === last ? 0 : index + 1, ArrowLeft: index === 0 ? last : index - 1, Home: 0, End: last }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    go(IDS[to]);
    document.getElementById(`ts-tab-${IDS[to]}`)?.focus();
  }

  const openCount = graph.data ? queueSize(graph.data) : 0;
  const ratifiedPill = ratified && ratified.version !== latest.version
    ? `v${ratified.version} · ratified${schema.data?.release_flag ? " · schema released" : ""}`
    : null;

  return (
    <div className="page scr-page ts-page">
      <ScreenHead
        workspace={["Theme Lab", "#/rdLab"]}
        crumbs={[["Define theme", "#/taxonomy"], [latest.name]]}
        title={latest.name}
        lead={<span className="ts-pills"><span className="chip">v{latest.version} · {latest.status}</span>{ratifiedPill && <span className="chip">{ratifiedPill}</span>}</span>}
      />
      <div role="tablist" aria-label="Steps" className="ts-tabs">
        {steps.map((s, i) => (
          <button
            key={s.id} type="button" role="tab" id={`ts-tab-${s.id}`} aria-controls="ts-panel"
            aria-selected={s.id === selected} tabIndex={s.id === selected ? 0 : -1} data-state={s.state}
            onClick={() => go(s.id)} onKeyDown={(e) => onKey(e, i)}
          >
            <span className="ts-num" aria-hidden="true">{s.number}</span>
            <strong><span className="visually-hidden">Step {s.number}: </span>{s.title}</strong>
            <span className="ts-line">{s.line}</span>
          </button>
        ))}
      </div>
      {ratified && onUseInTheme && (
        <p><a className="ts-next" href="#/theme" onClick={(e) => { e.preventDefault(); onUseInTheme(taxonomyId); }}>Next: Theme Builder →</a></p>
      )}
      <section role="tabpanel" id="ts-panel" aria-labelledby={`ts-tab-${selected}`} className="card ts-panel">
        {selected === "activities" && <TaxonomyStepActivities latest={latest} versions={versions} activities={activities} onActivities={setActivities} onChange={refresh} />}
        {selected === "graph" && <GraphPanel latest={latest} graph={graph} />}
        {selected === "ratify" && <RatifyPanel latest={latest} open={openCount} loading={graph.isPending} onDone={() => { refresh(); client.invalidateQueries({ queryKey: ["taxonomy-schema", taxonomyId] }); }} />}
        {selected === "schema" && <TaxonomyStepSchema ratified={ratified} />}
      </section>
    </div>
  );
}

function GraphPanel({ latest, graph }: { latest: Taxonomy; graph: ReturnType<typeof useThemeGraph> }) {
  const [focus, setFocus] = useState<string | undefined>(undefined);
  const draft = latest.status === "draft";
  if (graph.isPending) return <p className="muted" role="status">Loading the graph…</p>;
  if (hasNoGraph(graph)) {
    return draft
      ? <NoGraph taxonomyId={latest.taxonomy_id} version={latest.version} draft />
      : <p>Version {latest.version} is ratified without a graph. Start version {latest.version + 1} in step 1 to add one.</p>;
  }
  if (graph.isError) return <p className="error-text" role="alert">The graph could not be loaded: {errorDetail(graph.error)}</p>;
  return (
    <div className="tg-embed">
      <p><a href={graphUrl(latest.taxonomy_id, latest.version)}>Open full graph</a></p>
      <GraphTabs graph={graph.data} taxonomyId={latest.taxonomy_id} version={latest.version} nodeId={focus} onPick={setFocus} readOnly={!draft} />
    </div>
  );
}

function RatifyPanel({ latest, open, loading, onDone }: { latest: Taxonomy; open: number; loading: boolean; onDone: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const acts = latest.theme.activities;
  const checks: [string, boolean][] = [
    ["Every activity has an in-scope text and seed keywords", acts.every((a) => a.in_scope_description.trim() && a.seed_keywords.length > 0)],
    ["Mapped to an industry classification", acts.some((a) => a.sector_codes?.length)],
    [open > 0 ? `No open graph proposals (${open} open)` : "No open graph proposals", open === 0],
  ];
  async function ratify() {
    setConfirming(false);
    setBusy(true);
    setError(null);
    try {
      await api.ratifyTaxonomy(latest.taxonomy_id, { version: latest.version });
      onDone();
    } catch (err) {
      setError(errorDetail(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <ul className="plain-list ts-checks" aria-label="Before ratifying">
        {checks.map(([label, met]) => <li key={label} data-met={met}><span aria-hidden="true">{met ? "✓" : "○"}</span> {label}<span className="visually-hidden">{met ? " (met)" : " (not met)"}</span></li>)}
      </ul>
      {latest.status === "ratified" ? (
        <p>Ratified by {latest.ratified_by} on {(latest.ratified_at ?? "").slice(0, 10)}</p>
      ) : (
        <div className="toolbar">
          <button onClick={() => setConfirming(true)} disabled={busy || loading || open > 0}>Ratify version {latest.version}…</button>
          {open > 0 && <span className="muted">Decide the {open} open graph proposals first.</span>}
        </div>
      )}
      {confirming && (
        <ConfirmSignedIn title={`Ratify ${latest.name} version ${latest.version}?`} confirmLabel={`Ratify version ${latest.version}`} onConfirm={ratify} onCancel={() => setConfirming(false)}>
          <p>Ratifying records that a named person approved this version. Later edits become a new version; this one stays exactly as ratified.</p>
        </ConfirmSignedIn>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </>
  );
}
