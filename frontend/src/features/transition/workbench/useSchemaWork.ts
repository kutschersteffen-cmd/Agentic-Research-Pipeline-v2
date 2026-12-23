import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiMessage } from "../../../lib/apiError";
import { useMe } from "../../../lib/reviewer";
import type { DataPointSchema, FieldDefinition } from "../../../types";
import { RULEBOOK_SCHEMA_ID } from "../../data_hub/definitions/schemaEdit";
import { saveDraft } from "./queries";

/** Whether the person may change `schemaId`: a viewer may not, and nobody may change the rule book. */
export function useMayEdit(schemaId?: string): boolean {
  const me = useMe();
  return !!me && me.role !== "viewer" && schemaId !== RULEBOOK_SCHEMA_ID;
}

/** A next version that is still only in the browser: its content, which carries the number of the version it started from. */
export interface Work { schema: DataPointSchema; changed: boolean }

/** The content a person works on. A draft is stored with every change; a released schema gets a next version that stays in the browser until
 * it is saved. `shown` is that next version, else the stored latest one. `firstNote` is a message from the screen before. */
export function useSchemaWork(latest: DataPointSchema, firstNote: string | null = null) {
  const client = useQueryClient();
  const [work, setWork] = useState<Work | null>(null);
  const [note, setNote] = useState(firstNote);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const shown = work?.schema ?? latest;

  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: ["schema", latest.schema_id] }),
    client.invalidateQueries({ queryKey: ["schema-overview"] }),
  ]);

  /** Stores the shown content with `fields` and answers what is stored now; null when the server refused, then `error` says why and nothing
   * is lost. `said` is the note after it. */
  async function store(fields: FieldDefinition[], said?: string): Promise<DataPointSchema | null> {
    setBusy(true);
    setError(null);
    try {
      const saved = await saveDraft(latest, { ...shown, fields });
      client.setQueryData(["schema", latest.schema_id, "latest"], saved);
      void refresh();
      setWork(null);
      setNote(said ?? ((saved.version ?? 1) > 1 ? "Saved. Changed fields are marked." : "Saved."));
      return saved;
    } catch (err) {
      setError(apiMessage(err));
      return null;
    } finally {
      setBusy(false);
    }
  }

  /** Takes over changed fields: into the next version when one is open, else into the stored draft. */
  async function keep(fields: FieldDefinition[]): Promise<DataPointSchema | null> {
    if (!work) return store(fields);
    const schema = { ...shown, fields };
    setWork({ schema, changed: true });
    return schema;
  }

  const start = (from: DataPointSchema) => { setWork({ schema: from, changed: false }); setNote(null); };
  return { shown, work, note, error, busy, setNote, setError, start, drop: () => setWork(null), keep, store, refresh };
}
