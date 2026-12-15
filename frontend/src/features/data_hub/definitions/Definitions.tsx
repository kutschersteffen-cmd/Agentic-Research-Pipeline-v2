import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { StepTabs } from "../../../components/StepTabs";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import type { DataPointSchema, SchemaDraftRow, SchemaOverviewRow } from "../../../types";
import { BenchmarkList } from "./benchmarks/BenchmarkList";
import { BenchmarkPage } from "./benchmarks/BenchmarkPage";
import { NewSchemaDialog } from "./NewSchemaDialog";
import { DraftPane, DraftsSection } from "./SchemaDrafts";
import { SchemaWorkbench } from "./SchemaWorkbench";
import { draftHref, returnAddress, taxonomyOfSchemaId } from "./schemaEdit";

const WORKSPACES = ["Argus", "R&D Lab", "Transition"] as const;
/** The API keeps the old workspace names; the screen shows the current ones. */
const WORKSPACE_LABEL: Record<(typeof WORKSPACES)[number], string> = { Argus: "Argus View", "R&D Lab": "Theme Lab", Transition: "Design Studio" };
const href = (schemaId: string) => `#/definitions/extraction/${encodeURIComponent(schemaId)}`;

/** Left column: a search box, a filter per workspace with its count, then the schemas grouped by workspace. */
function SchemaList({ rows, drafts, selected, draft, onNew }: { rows: SchemaOverviewRow[]; drafts: SchemaDraftRow[]; selected: string | null; draft: string | null; onNew?: () => void }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<(typeof WORKSPACES)[number] | "All">("All");
  const needle = query.trim().toLowerCase();
  const shown = rows.filter((r) => (filter === "All" || r.workspace === filter) && (!needle || `${r.name} ${r.schema_id}`.toLowerCase().includes(needle)));
  return (
    <nav className="defs-list" aria-label="Schemas">
      {onNew && <button type="button" onClick={onNew}>New schema</button>}
      <DraftsSection drafts={drafts} selected={draft} />
      <input type="search" aria-label="Find a schema" placeholder="Find a schema" value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="sub-nav" role="group" aria-label="Workspace">
        {(["All", ...WORKSPACES] as const).map((w) => (
          <button key={w} type="button" aria-pressed={filter === w} onClick={() => setFilter(w)}>
            {w === "All" ? "All" : `${WORKSPACE_LABEL[w]} ${rows.filter((r) => r.workspace === w).length}`}
          </button>
        ))}
      </div>
      {WORKSPACES.map((w) => {
        const group = shown.filter((r) => r.workspace === w);
        return group.length > 0 && (
          <section key={w} aria-label={WORKSPACE_LABEL[w]}>
            <h2>{WORKSPACE_LABEL[w]}</h2>
            <ul>
              {group.map((r) => (
                <li key={r.schema_id}>
                  <a href={href(r.schema_id)} aria-current={r.schema_id === selected ? "page" : undefined}>
                    <strong>{r.name}</strong>
                    <small className="muted">{`v${r.latest_version} · ${r.state}`}</small>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      {shown.length === 0 && <p className="muted">No schema matches.</p>}
    </nav>
  );
}

/** `#/definitions/extraction[/<schema id>]` or `#/definitions/benchmarks[/<benchmark id>/<step>]`: the two tabs of Definitions. */
export function Definitions({ schemaId, search = "", benchmarks }: { schemaId?: string; search?: string; benchmarks?: string[] }) {
  const me = useMe();
  const canEdit = !!me && me.role !== "viewer";
  return (
    <div className="page scr-page defs-page">
      <ScreenHead
        workspace={["Argus View", "#/argus"]}
        crumbs={[["Definitions"]]}
        title="Definitions"
        lead="Create and verify extraction schemas for Argus View, Theme Lab and Design Studio."
      />
      <StepTabs
        label="Definitions"
        tabs={[{ id: "extraction", label: "Extraction" }, { id: "benchmarks", label: "Benchmarks" }]}
        active={benchmarks ? "benchmarks" : "extraction"}
        onSelect={(id) => { window.location.hash = `/definitions/${id}`; }}
      />
      {benchmarks
        ? benchmarks[0] ? <BenchmarkPage key={benchmarks[0]} id={benchmarks[0]} step={benchmarks[1]} search={search} canEdit={canEdit} /> : <BenchmarkList canEdit={canEdit} />
        : <ExtractionTab schemaId={schemaId} search={search} canCreate={canEdit} />}
    </div>
  );
}

/** `#/definitions/extraction[/<schema id>]`: every extraction schema by workspace, and the workbench of the chosen one.
 * `?draft=<id>` opens a schema drafted from a document instead; `&return=<address>` sends the saved schema back there. */
function ExtractionTab({ schemaId, search, canCreate }: { schemaId?: string; search: string; canCreate: boolean }) {
  const client = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [unsaved, setUnsaved] = useState<DataPointSchema | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const query = new URLSearchParams(search);
  const draftId = schemaId ? null : query.get("draft");
  // From a theme's last step (`?theme=<taxonomy id>`, spec research-workbench slice 6): the New schema dialog opens with the theme's name.
  const themeId = query.get("theme");
  const theme = useQuery({ queryKey: ["taxonomy-versions", themeId], queryFn: () => api.listTaxonomyVersions(themeId!), enabled: !!themeId, retry: false });
  const themeName = theme.data?.versions.reduce<{ name: string; version: number } | null>((a, v) => (!a || v.version > a.version ? v : a), null)?.name ?? null;
  const [themeOffered, setThemeOffered] = useState(false);
  useEffect(() => {
    if (themeName && canCreate && !schemaId && !draftId && !themeOffered) { setThemeOffered(true); setCreating(true); }
  }, [themeName, canCreate, schemaId, draftId, themeOffered]);
  const overview = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const drafts = useQuery({
    queryKey: ["schema-drafts"], queryFn: () => api.listSchemaDrafts(), retry: false,
    refetchInterval: (q) => (q.state.data?.drafts.some((d) => d.status === "running") ? 3000 : false),
  });
  const rows = overview.data ?? [];
  const row = rows.find((r) => r.schema_id === schemaId);
  const generated = row?.workspace === "R&D Lab" && schemaId ? taxonomyOfSchemaId(schemaId) : null;

  const open = (id: string) => { window.location.hash = href(id).slice(1) + (themeId ? `?theme=${encodeURIComponent(themeId)}` : ""); };
  const created = (id: string) => { setCreating(false); void client.invalidateQueries({ queryKey: ["schema-overview"] }); open(id); };
  const drafted = (schema: DataPointSchema) => { setCreating(false); setUnsaved(schema); open(schema.schema_id); };
  const listDrafts = () => client.invalidateQueries({ queryKey: ["schema-drafts"] });
  const documentReady = (id: string) => { setCreating(false); void listDrafts(); window.location.hash = draftHref(id).slice(1); };

  /** A draft's schema is registered: mark the draft saved, then go back to where the draft was started or to the schema. */
  const draftSaved = async (saved: DataPointSchema) => {
    setSaveError(null);
    try {
      await api.markSchemaDraftSaved(draftId!, saved.schema_id);
    } catch (err) {
      setSaveError(`${saved.schema_id} is saved, but its draft could not be marked saved: ${apiMessage(err)}`);
      return;
    }
    void listDrafts();
    void client.invalidateQueries({ queryKey: ["schema-overview"] });
    const back = returnAddress(query.get("return"), saved.schema_id, draftId!);
    if (back) window.location.hash = back;
    else open(saved.schema_id);
  };

  return (
    <>
      {overview.isError && <p className="error-text" role="alert">{apiMessage(overview.error)}</p>}
      <div className={`defs-split${schemaId || draftId ? " defs-split-open" : ""}`}>
        <SchemaList
          rows={rows} drafts={drafts.data?.drafts ?? []} selected={schemaId ?? null} draft={draftId}
          onNew={canCreate && overview.isSuccess ? () => setCreating(true) : undefined}
        />
        <div className="defs-pane card">
          {(schemaId || draftId) && <a className="defs-back" href="#/definitions/extraction">All schemas</a>}
          {themeId && schemaId && <p><a href={`#/taxonomy/theme/${encodeURIComponent(themeId)}/schema?schema=${encodeURIComponent(schemaId)}`}>Use this schema</a> for {themeName ?? "the theme"} and go back to its steps.</p>}
          {saveError && <p className="error-text" role="alert">{saveError}</p>}
          {draftId
            ? <DraftPane draftId={draftId} onSaved={(saved) => void draftSaved(saved)} />
            : schemaId
            ? <SchemaWorkbench
                key={schemaId}
                schemaId={schemaId}
                unsaved={unsaved?.schema_id === schemaId ? unsaved : undefined}
                taxonomy={generated ?? undefined}
                onChange={() => { setUnsaved(null); void client.invalidateQueries({ queryKey: ["schema-overview"] }); }}
              />
            : <p className="muted">Choose a schema, or start a new one.</p>}
        </div>
      </div>
      {creating && (
        <NewSchemaDialog
          rows={rows} initialName={themeName ?? undefined} onClose={() => setCreating(false)} onCreated={created} onDrafted={drafted}
          onDocumentStarted={() => void listDrafts()} onDocumentReady={documentReady}
        />
      )}
    </>
  );
}
