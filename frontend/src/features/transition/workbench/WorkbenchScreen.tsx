import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import { SchemaView } from "./SchemaView";
import { SchemaWindow } from "./SchemaWindow";
import { matching } from "./tables";
import "./workbench.css";

const HOME = "/transition/workbench";

/** `#/transition/workbench[/<schema id>[/versions]]`: find a schema in a window of five rows, read and edit it below (spec schema-workbench-a). */
export function WorkbenchScreen({ params: [address, part] }: { params: string[] }) {
  const me = useMe();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const overview = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  if (address === "new") return <Navigate to="/definitions/extraction" replace />; // its own screen follows with slice 2

  const all = overview.data ?? [];
  const rows = matching(all, search);
  const chosen = address ?? all[0]?.schema_id ?? null;
  const noMatch = all.length > 0 && !rows.length;
  const newSchema = !!me && me.role !== "viewer" && <button type="button" onClick={() => void navigate(`${HOME}/new`)}>New schema</button>;
  return (
    <div className="page ti-page scr-page ds-page swb">
      <ScreenHead reportTitle title="Schema Workbench" />
      <div className="swb-top">
        <input type="search" aria-label="Find a schema" placeholder="Find a schema" value={search} onChange={(e) => setSearch(e.target.value)} />
        {newSchema}
      </div>
      <SchemaWindow
        rows={rows} chosen={chosen} onChoose={(id) => void navigate(`${HOME}/${encodeURIComponent(id)}`)}
        empty={overview.isPending ? "Loading…" : search.trim() ? "No match" : "No schemas yet"}
      />
      <div className="swb-below">
        {overview.isError && <p className="error-text" role="alert">{apiMessage(overview.error)}</p>}
        {noMatch && (
          <div className="swb-split swb-split-wide">
            <section className="swb-left">
              <h2>No schema named “{search.trim()}”</h2>
              <p className="muted">Check the spelling, or build a new schema.</p>
              <div className="toolbar">{newSchema}<button type="button" className="secondary" onClick={() => setSearch("")}>Show all schemas</button></div>
            </section>
            <section className="swb-right"><h2>What happens next</h2><p className="muted">The search looks at schema names and field names.</p></section>
          </div>
        )}
        {/* Hidden, not removed: it may hold changes that are not saved. */}
        <div className="swb-chosen" hidden={noMatch}>
          {chosen && <SchemaView key={chosen} schemaId={chosen} part={part} row={all.find((r) => r.schema_id === chosen)} />}
        </div>
      </div>
    </div>
  );
}
