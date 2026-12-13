import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { StepTabs } from "../../../components/StepTabs";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import type { DataPointSchema, SchemaOverviewRow } from "../../../types";
import { BenchmarkList } from "./benchmarks/BenchmarkList";
import { BenchmarkPage } from "./benchmarks/BenchmarkPage";
import { NewSchemaDialog } from "./NewSchemaDialog";
import { SchemaWorkbench } from "./SchemaWorkbench";
import { taxonomyOfSchemaId } from "./schemaEdit";

const WORKSPACES = ["Argus", "R&D Lab", "Transition"] as const;
/** The API keeps the old workspace names; the screen shows the current ones. */
const WORKSPACE_LABEL: Record<(typeof WORKSPACES)[number], string> = { Argus: "Argus View", "R&D Lab": "Theme Lab", Transition: "Design Studio" };
const href = (schemaId: string) => `#/definitions/extraction/${encodeURIComponent(schemaId)}`;

/** Left column: a search box, a filter per workspace with its count, then the schemas grouped by workspace. */
function SchemaList({ rows, selected, onNew }: { rows: SchemaOverviewRow[]; selected: string | null; onNew?: () => void }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<(typeof WORKSPACES)[number] | "All">("All");
  const needle = query.trim().toLowerCase();
  const shown = rows.filter((r) => (filter === "All" || r.workspace === filter) && (!needle || `${r.name} ${r.schema_id}`.toLowerCase().includes(needle)));
  return (
    <nav className="defs-list" aria-label="Schemas">
      {onNew && <button type="button" onClick={onNew}>New schema</button>}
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
export function Definitions({ schemaId, benchmarks }: { schemaId?: string; benchmarks?: string[] }) {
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
        ? benchmarks[0] ? <BenchmarkPage key={benchmarks[0]} id={benchmarks[0]} step={benchmarks[1]} canEdit={canEdit} /> : <BenchmarkList canEdit={canEdit} />
        : <ExtractionTab schemaId={schemaId} canCreate={canEdit} />}
    </div>
  );
}

function ExtractionTab({ schemaId, canCreate }: { schemaId?: string; canCreate: boolean }) {
  const client = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [unsaved, setUnsaved] = useState<DataPointSchema | null>(null);
  const overview = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const rows = overview.data ?? [];
  const row = rows.find((r) => r.schema_id === schemaId);
  const generated = row?.workspace === "R&D Lab" && schemaId ? taxonomyOfSchemaId(schemaId) : null;

  const open = (id: string) => { window.location.hash = href(id).slice(1); };
  const created = (id: string) => { setCreating(false); void client.invalidateQueries({ queryKey: ["schema-overview"] }); open(id); };
  const drafted = (schema: DataPointSchema) => { setCreating(false); setUnsaved(schema); open(schema.schema_id); };

  return (
    <>
      {overview.isError && <p className="error-text" role="alert">{apiMessage(overview.error)}</p>}
      <div className={`defs-split${schemaId ? " defs-split-open" : ""}`}>
        <SchemaList rows={rows} selected={schemaId ?? null} onNew={canCreate && overview.isSuccess ? () => setCreating(true) : undefined} />
        <div className="defs-pane card">
          {schemaId && <a className="defs-back" href="#/definitions/extraction">All schemas</a>}
          {schemaId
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
      {creating && <NewSchemaDialog rows={rows} onClose={() => setCreating(false)} onCreated={created} onDrafted={drafted} />}
    </>
  );
}
