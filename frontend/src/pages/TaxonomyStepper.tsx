import "../styles/taxonomyStepper.css";
import { useContext, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { ConfirmSignedIn } from "../components/ConfirmSignedIn";
import { ScreenHead } from "../components/ScreenHead";
import { StandardsMappingDisplay } from "../components/ActivityEditorTable";
import { AuthoritativeSourcesPanel } from "../components/AuthoritativeSourcesPanel";
import { DownstreamHandoffPanel } from "../components/DownstreamHandoffPanel";
import { GovernanceControls } from "../components/GovernanceControls";
import { PreFilterCascadePanel } from "../components/PreFilterCascadePanel";
import { PreFlightCheck } from "../components/PreFlightCheck";
import { ThemeSetup } from "../components/workbench/ThemeSetup";
import { TaxonomyStepActivities } from "../components/TaxonomyStepActivities";
import { TaxonomyStepSchema } from "../components/TaxonomyStepSchema";
import { taxonomySchemaQuery } from "../lib/taxonomySchemaQuery";
import { errorDetail } from "../lib/themeLayers";
import { graphUrl } from "../lib/themeGraphView";
import { taxonomySteps } from "../lib/taxonomySteps";
import { SetupButton } from "../components/workbench/SetupButton";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { flowStepOf } from "../lib/themeFlow";
import { useThemeSetup } from "../lib/themeSetup";
import { toggledList } from "../lib/toggledList";
import type { ActivityDefinition, Taxonomy } from "../types";
import { useThemeGraph } from "../lib/useThemeGraph";
import { GraphTabs, hasNoGraph, NoGraph, queueSize } from "./ThemeGraph";

interface Props {
  taxonomyId: string;
  /** The `<step>` of `#/taxonomy/theme/<id>/<step>`: one of the five steps of New theme, or `graph` (part of the second); anything else acts as the second. */
  step?: string;
  onUseInTheme?: (taxonomyId: string) => void;
}

/** One page per theme (spec research-workbench, slice 6): the five steps of New theme, one page each. The steps are the dot stepper in the
 * list pane (components/workbench/ThemeLabList); the draft's settings and the selected activity are in the panel. */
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
  // Without a step in the address the page opens on the first one that is not finished, as before.
  const { current } = taxonomySteps({ versions, graph: graph.data ?? null, schema: !ratified ? undefined : schema.data && { release_flag: !!schema.data.release_flag } });
  const shown = step ? flowStepOf(step) : flowStepOf(current);
  const [activities, setActivities] = useState<ActivityDefinition[]>(latest.theme.activities);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- only a new version or status resets the typed list
  useEffect(() => setActivities(latest.theme.activities), [latest.version, latest.status]);
  const showPanel = useContext(PanelShowContext);
  const [selectedId, setSelected] = useState<string | null>(null);
  const setSelectedId = (id: string | null) => { setSelected(id); if (id) showPanel(); };
  const setup = useThemeSetup(taxonomyId);
  const descoped = useMemo(() => new Set(setup.values.descoped_activity_ids), [setup.values.descoped_activity_ids]);

  const refresh = () => client.invalidateQueries({ queryKey: ["taxonomy-versions", taxonomyId] });
  const openCount = graph.data ? queueSize(graph.data) : 0;
  const ratifiedPill = ratified && ratified.version !== latest.version ? `v${ratified.version} · ratified` : null;

  const selected = activities.find((a) => a.activity_id === selectedId);
  const panel = useMemo<PanelSelection>(() => ({
    title: selected?.name ?? latest.name,
    detail: selected ? "Activity" : `v${latest.version} · ${latest.status}`,
    tabs: {},
    panes: [
      ...(selected ? [{ id: "activity", label: "Activity", content: <ActivityDetail activity={selected} out={descoped.has(selected.activity_id)} /> }] : []),
      {
        id: "setup",
        label: "Setup",
        content: (
          <ThemeSetup
            values={setup.values}
            onChange={setup.change}
            version={setup.version}
            synced={setup.synced}
            conflict={setup.conflict}
            onReload={setup.reload}
            hasGraph={Boolean(graph.data)}
          />
        ),
      },
    ],
  }), [selected, latest.name, latest.version, latest.status, descoped, setup.values, setup.change, setup.version, setup.synced, setup.conflict, setup.reload, graph.data]);
  useContextSelection(panel);

  return (
    <div className="page scr-page ts-page tl-page">
      <ScreenHead
        workspace={["Theme Lab", "#/rdLab"]}
        crumbs={[["New theme", "#/rdLab/new"], [latest.name]]}
        aside={<SetupButton />}
        title={latest.name}
        lead={<span className="ts-pills"><span className="chip">v{latest.version} · {latest.status}</span>{ratifiedPill && <span className="chip">{ratifiedPill}</span>}</span>}
      />
      {ratified && onUseInTheme && (
        <p><a className="ts-next" href="#/rdLab/match" onClick={(e) => { e.preventDefault(); onUseInTheme(taxonomyId); }}>Next: Match companies →</a></p>
      )}
      {shown === "describe" && (
        <>
          <section aria-label="Describe">
            <dl className="tl-detail-list">
              <dt>Name</dt><dd>{latest.name}</dd>
              <dt>Description</dt><dd>{latest.theme.description || "—"}</dd>
              <dt>Method</dt><dd>{latest.derivation_method.replace(/_/g, " ")}</dd>
              <dt>Notes</dt><dd>{latest.source_notes || "—"}</dd>
            </dl>
          </section>
          <AuthoritativeSourcesPanel
            themeName={latest.name}
            selectedSources={setup.values.sources}
            onToggleSource={(name) => setup.change({ sources: toggledList(setup.values.sources, name) })}
          />
          <PreFilterCascadePanel
            taxonomyId={taxonomyId}
            hasGraph={Boolean(graph.data)}
            universeSourceId={setup.values.universe_source_id}
            regionsExcluded={setup.values.regions_excluded}
            sectorsExcluded={setup.values.sectors_excluded}
            marketCapMinUsdM={setup.values.market_cap_min_usd_m}
            marketCapMaxUsdM={setup.values.market_cap_max_usd_m}
            dataRules={setup.values.data_rules as never}
            onChange={setup.change}
          />
        </>
      )}
      {shown === "activities" && (
        <>
          <section aria-label="Activities">
            <TaxonomyStepActivities
              latest={latest} versions={versions} activities={activities} onActivities={setActivities} onChange={refresh}
              descoped={descoped} onDescope={(id) => setup.change({ descoped_activity_ids: toggledList(setup.values.descoped_activity_ids, id) })}
              selectedId={selectedId} onSelect={setSelectedId}
            />
          </section>
          <section aria-label="Value chain">
            <h2>Value chain</h2>
            <GraphPanel latest={latest} graph={graph} />
          </section>
        </>
      )}
      {shown === "topics" && <p className="muted">No material topics defined yet.</p>}
      {shown === "ratify" && (
        <>
          <RatifyPanel latest={latest} open={openCount} loading={graph.isPending} onDone={() => { refresh(); client.invalidateQueries({ queryKey: ["taxonomy-schema", taxonomyId] }); }} />
          <details className="tl-disclosure">
            <summary>Pre-flight batch check</summary>
            <PreFlightCheck taxonomyId={taxonomyId} activityCount={activities.length} companies={[]} />
          </details>
          <details className="tl-disclosure">
            <summary>Governance & MNPI controls</summary>
            <GovernanceControls
              taxonomyId={taxonomyId}
              companyCount={activities.length}
              initialWorkspace={{
                taxonomy_id: taxonomyId,
                version: setup.version,
                sources: setup.values.sources,
                graph_enabled: setup.values.graph,
                roles: setup.values.roles,
                depth: setup.values.depth,
                descoped_activity_ids: setup.values.descoped_activity_ids,
                regions_excluded: setup.values.regions_excluded,
                sectors_excluded: setup.values.sectors_excluded,
                market_cap_min_usd_m: setup.values.market_cap_min_usd_m,
                market_cap_max_usd_m: setup.values.market_cap_max_usd_m,
                inclusion_rules: [],
                exclusion_rules: [],
                universe_source_id: setup.values.universe_source_id,
                data_rules: setup.values.data_rules,
                reuse_cached_filings: true,
                thesis_text: "",
                lifecycle_state: latest.status === "ratified" ? "ratified" : "draft",
                taxonomy_version: latest.version,
                submitted_by: null,
                ratified_by: latest.ratified_by ?? null,
                ratified_at: null,
                override_log: [],
                mnpi_doc_ids: [],
                updated_by: null,
                updated_at: null,
              }}
            />
          </details>
          <details className="tl-disclosure">
            <summary>Downstream handoffs & StewardIQ</summary>
            <DownstreamHandoffPanel taxonomyId={taxonomyId} taxonomyVersion={latest.version} />
          </details>
        </>
      )}
      {shown === "schema" && <TaxonomyStepSchema ratified={ratified} />}
    </div>
  );
}

/** The panel's Activity tab: what the activity covers, its keywords and source, and its codes with their meaning. */
function ActivityDetail({ activity: a, out }: { activity: ActivityDefinition; out: boolean }) {
  return (
    <div className="tl-detail">
      <p><strong>{out ? "Out of scope" : "In scope"}</strong></p>
      <dl className="tl-detail-list">
        <dt>In scope</dt><dd>{a.in_scope_description || "—"}</dd>
        <dt>Out of scope</dt><dd>{a.out_of_scope_description || "—"}</dd>
        <dt>Keywords</dt><dd>{a.seed_keywords.join(", ") || "—"}</dd>
        <dt>Source</dt><dd>{a.source_citation ? `“${a.source_citation.quote}”` : "—"}</dd>
      </dl>
      {a.standards_mapping ? <StandardsMappingDisplay mapping={a.standards_mapping} /> : <p className="muted">No codes mapped yet.</p>}
    </div>
  );
}

/** The theme graph of the latest version, read-only once ratified. */
export function GraphPanel({ latest, graph }: { latest: Taxonomy; graph: ReturnType<typeof useThemeGraph> }) {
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
