import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { schemaPath } from "../../../lib/schemaAddress";
import type { DataPointSchema, SchemaOverviewRow } from "../../../types";
import { RULEBOOK_SCHEMA_ID } from "../../data_hub/definitions/schemaEdit";
import { useSource } from "./queries";
import { WORKSPACE_NAMES } from "./tables";
import { Icon } from "../../../components/Icon";

/** `v2 · draft · 3 fields`, for a released or read-only schema also where it is used. */
function headLine(schema: DataPointSchema, row: SchemaOverviewRow | undefined, holds: string): string {
  const state = schema.schema_id === RULEBOOK_SCHEMA_ID ? "read-only" : schema.release_flag ? "released" : "draft";
  const line = `v${schema.version} · ${state} · ${holds}`;
  return state !== "draft" && row ? `${line} · used in ${WORKSPACE_NAMES[row.workspace]}` : line;
}

/** The next steps of a schema: test it, and release a draft. `quiet` where another button is the main one. */
export function NextSteps({ latest, quiet }: { latest: DataPointSchema; quiet?: boolean }) {
  const navigate = useNavigate();
  const to = (part: string) => () => void navigate(`${schemaPath(latest.schema_id)}/${part}`);
  return (
    <>
      <button type="button" className="secondary" onClick={to("test")}>Test</button>
      {!latest.release_flag && <button type="button" className={quiet ? "secondary" : undefined} onClick={to("release")}><Icon name="Approve" />Release</button>}
    </>
  );
}

/** Name, state and buttons (`children`) of the chosen schema, and one line about it: `message`, else `hint`. */
export function SchemaHead({ latest, row, holds, hint, message, children }: {
  latest: DataPointSchema;
  row: SchemaOverviewRow | undefined;
  /** What the list below holds: `3 fields`, `4 rules on 7 fields`. */
  holds: string;
  hint: string;
  message: ReactNode;
  children: ReactNode;
}) {
  const source = useSource(latest.schema_id);
  return (
    <>
      <h2>{latest.name}</h2>
      <p className="swb-line">
        {headLine(latest, row, holds)}
        {source && <> · read from <FileLink open url={api.schemaDraftDocumentUrl(source.draft_id)} name={source.file_name}>{source.file_name}</FileLink></>}
      </p>
      <div className="toolbar">{children}</div>
      <div className="swb-note">
        <p className="muted" data-covered={!!message || undefined} aria-hidden={!!message}>{hint}</p>
        <p role="status">{message}</p>
      </div>
    </>
  );
}
