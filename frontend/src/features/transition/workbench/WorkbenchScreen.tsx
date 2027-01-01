import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import type { Taxonomy } from "../../../types";
import { ScreenHead } from "../../../components/ScreenHead";
import { crateHref, WORKBENCH } from "../../../lib/schemaAddress";
import { taxonomyRows } from "../../../lib/workbenchInventory";
import { DraftScreen } from "./DraftScreen";
import { NewSchema } from "./NewSchema";
import { useDrafts, useThemeName } from "./queries";
import { groupOf } from "./crate";
import { SchemaCrate } from "./SchemaCrate";
import { SchemaView } from "./SchemaView";
import { SchemaWindow } from "./SchemaWindow";
import { TaxonomyWindow } from "./TaxonomyWindow";
import { TemplateScreen } from "./TemplateScreen";
import { draftKey, draftRow, matching, schemaRows, type WindowRow } from "./tables";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { useMayEdit } from "./useSchemaWork";
import "./workbench.css";
import { WideSplit } from "./WideSplit";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";

const LISTS = ["crate", "taxonomies", "template"] as const; // beside the schemas themselves

/** `#/transition/workbench[/<schema id>[/versions|/rules|/test|/release]]`: find a schema in a window of five rows, read and edit it below (spec schema-workbench-a).
 * `?list=crate` shows all schemas as cards; `/new` starts a schema, `/new?draft=<id>` shows the draft ARP writes. */
export function WorkbenchScreen({ params: [address, part] }: { params: string[] }) {
  const navigate = useNavigate();
  const query = new URLSearchParams(useLocation().search);
  const [search, setSearch] = useState("");
  const overview = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() });
  const list = LISTS.find((l) => l === query.get("list")) ?? "schemas";
  const taxonomies = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[], enabled: list === "taxonomies" });
  const drafts = useDrafts().data ?? [];
  const themeId = query.get("theme");
  const themeName = useThemeName(themeId);
  const [typed, setTyped] = useState(false);
  const { ask, question } = useLeaveQuestion(typed, () => setTyped(false));
  /** The app asks by itself when the path changes; from a new schema to a draft only the query does. */
  const choose = ({ to }: WindowRow) => (typed && to.startsWith(`${WORKBENCH}/new?`) ? ask(() => void navigate(to)) : void navigate(to));

  const all = overview.data ?? [];
  const isNew = address === "new";
  const draftId = isNew ? query.get("draft") : null;
  const schemaId = isNew ? null : address ?? all[0]?.schema_id ?? null;
  const rows = [...matching(drafts, search).map(draftRow), ...schemaRows(all, search)];
  const noMatch = list === "schemas" && !!search.trim() && overview.isSuccess && !rows.length;
  const words = search.trim().toLowerCase();
  const taxonomyList = taxonomyRows(taxonomies.data ?? []).filter((r) => !words || `${r.name} ${r.status}`.toLowerCase().includes(words));
  const find = list === "taxonomies" ? "Find a taxonomy" : "Find a schema";
  const mayEdit = useMayEdit();
  const newSchema = mayEdit && <button type="button" onClick={() => void navigate(`${WORKBENCH}/new`)}><Icon name="Add" />New schema</button>;
  return (
    <div className="page ti-page scr-page ds-page swb">
      <ScreenHead reportTitle title="Schema Workbench" />
      <div className="swb-top">
        <nav className="seg" aria-label="List">
          <a href={address && address !== "new" ? `#${WORKBENCH}/${encodeURIComponent(address)}` : `#${WORKBENCH}?list=schemas`} aria-current={list === "schemas" ? "page" : undefined}>Schemas</a>
          <a href={crateHref(null, isNew ? null : address)} aria-current={list === "crate" ? "page" : undefined}>Crate</a>
          <a href={`#${WORKBENCH}?list=taxonomies`} aria-current={list === "taxonomies" ? "page" : undefined}>Taxonomies</a>
          <a href={`#${WORKBENCH}?list=template`} aria-current={list === "template" ? "page" : undefined}>Template</a>
        </nav>
        {list !== "template" && <input type="search" aria-label={find} placeholder={find} value={search} onChange={(e) => setSearch(e.target.value)} />}
        {newSchema}
      </div>
      {overview.isError && <LoadError what="The schemas" error={overview.error} />}
      {list === "taxonomies" && taxonomies.isError && <LoadError what="The taxonomies" error={taxonomies.error} />}
      {list === "template" ? <TemplateScreen /> : list === "crate" ? <SchemaCrate search={search} group={groupOf(query.get("group"))} chosen={query.get("card")} /> : list === "schemas" ? (
        <SchemaWindow
          rows={rows} chosen={draftId ? draftKey(draftId) : schemaId} onChoose={choose}
          empty={overview.isPending ? <span className="loading">Loading…</span> : overview.isError ? "Not loaded" : search.trim() ? "No match" : "No schemas yet"}
        />
      ) : (
        <TaxonomyWindow rows={taxonomyList} empty={taxonomies.isPending ? <span className="loading">Loading…</span> : taxonomies.isError ? "Not loaded" : words ? "No match" : "No taxonomies yet"} />
      )}
      <div className="swb-below" hidden={list !== "schemas"}>
        {noMatch && (
          <WideSplit next="The search looks at schema names, field names and technical ids.">
            <h2>No schema named “{search.trim()}”</h2>
            <p className="muted">Check the spelling, or build a new schema.</p>
            <div className="toolbar">{newSchema}<button type="button" className="secondary" onClick={() => setSearch("")}>Show all schemas</button></div>
          </WideSplit>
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
