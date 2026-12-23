import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import { DraftScreen } from "./DraftScreen";
import { NewSchema } from "./NewSchema";
import { useDrafts, useThemeName } from "./queries";
import { SchemaView } from "./SchemaView";
import { SchemaWindow } from "./SchemaWindow";
import { draftKey, draftRow, HOME, matching, schemaRow, type WindowRow } from "./tables";
import { useLeaveQuestion } from "./useLeaveQuestion";
import "./workbench.css";

/** `#/transition/workbench[/<schema id>[/versions]]`: find a schema in a window of five rows, read and edit it below (spec schema-workbench-a).
 * `/new` starts a schema, `/new?draft=<id>` shows the draft ARP writes. */
export function WorkbenchScreen({ params: [address, part] }: { params: string[] }) {
  const me = useMe();
  const navigate = useNavigate();
  const query = new URLSearchParams(useLocation().search);
  const [search, setSearch] = useState("");
  const overview = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const drafts = useDrafts().data ?? [];
  const themeId = query.get("theme");
  const themeName = useThemeName(themeId);
  const [typed, setTyped] = useState(false);
  const { ask, question } = useLeaveQuestion(typed, () => setTyped(false));
  /** The app asks by itself when the path changes; from a new schema to a draft only the query does. */
  const choose = ({ to }: WindowRow) => (typed && to.startsWith(`${HOME}/new?`) ? ask(() => void navigate(to)) : void navigate(to));

  const all = overview.data ?? [];
  const isNew = address === "new";
  const draftId = isNew ? query.get("draft") : null;
  const schemaId = isNew ? null : address ?? all[0]?.schema_id ?? null;
  const rows = [...matching(drafts, search).map(draftRow), ...matching(all, search).map(schemaRow)];
  const noMatch = !!search.trim() && overview.isSuccess && !rows.length;
  const mayEdit = !!me && me.role !== "viewer";
  const newSchema = mayEdit && <button type="button" onClick={() => void navigate(`${HOME}/new`)}>New schema</button>;
  return (
    <div className="page ti-page scr-page ds-page swb">
      <ScreenHead reportTitle title="Schema Workbench" />
      <div className="swb-top">
        <input type="search" aria-label="Find a schema" placeholder="Find a schema" value={search} onChange={(e) => setSearch(e.target.value)} />
        {newSchema}
      </div>
      <SchemaWindow
        rows={rows} chosen={draftId ? draftKey(draftId) : schemaId} onChoose={choose}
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
          {isNew && (draftId ? <DraftScreen key={draftId} draftId={draftId} mayEdit={mayEdit} />
            : mayEdit ? overview.isSuccess && <NewSchema schemas={all} drafts={drafts} themeName={themeName} onTyped={setTyped} />
            : <p className="muted">Your role can read schemas, not create them.</p>)}
          {themeId && address && !isNew && <p><a href={`#/taxonomy/theme/${encodeURIComponent(themeId)}/schema`}>Use this schema</a> for {themeName ?? "the theme"} and go back to its steps.</p>}
          {schemaId && <SchemaView key={schemaId} schemaId={schemaId} part={part} row={all.find((r) => r.schema_id === schemaId)} />}
        </div>
      </div>
      {question}
    </div>
  );
}
