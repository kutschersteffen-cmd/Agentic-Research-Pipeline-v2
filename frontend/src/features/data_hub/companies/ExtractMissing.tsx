import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../../../api/client";
import type { S } from "../../../types";
import { GapState } from "./GapState";
import { extractGaps } from "./api";
import { gapsKey, useGaps } from "./companyQueries";
import { apiMessage } from "../../../lib/apiError";
import "./companyPanel.css";

export type GapId = S["Gap"]["id"];

function UploadReport({ companyId }: { companyId: string }) {
  const cache = useQueryClient();
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadDocument(companyId, "annual_report", file),
    onSuccess: () => Promise.all([cache.invalidateQueries({ queryKey: gapsKey(companyId) }), cache.invalidateQueries({ queryKey: ["company-files", companyId] })]),
  });
  return (
    <div className="co-form">
      <p>No annual report is stored. Upload one to extract from it.</p>
      <label className="field-label">Annual report (PDF)<input type="file" accept="application/pdf,.pdf" disabled={upload.isPending} onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} /></label>
      {upload.isPending && <p className="muted loading" role="status">Uploading…</p>}
      {upload.isError && <p className="error-text" role="alert">{apiMessage(upload.error)}</p>}
    </div>
  );
}

/** The panel behind `Extract missing values` (spec company-page, slice 5): what an extraction could fill, read from the newest annual report. `only` ticks that one value. */
export function ExtractMissing({ companyId, only, onCancel }: { companyId: string; only?: GapId; onCancel: () => void }) {
  const query = useGaps(companyId);
  const [picked, setPicked] = useState<Partial<Record<GapId, boolean>>>({});
  const cache = useQueryClient();
  const start = useMutation({ mutationFn: (gaps: GapId[]) => extractGaps(companyId, gaps), onSettled: () => cache.invalidateQueries({ queryKey: gapsKey(companyId) }) });

  if (query.isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (query.isError) return <p className="error-text" role="alert">{apiMessage(query.error)}</p>;
  const { gaps, document } = query.data;
  if (!gaps.length) return <p>Nothing to extract. Every value we can extract is stored.</p>;
  if (!document) return <UploadReport companyId={companyId} />;

  const open = (g: S["Gap"]) => g.released && g.state !== "running";
  const ticked = (g: S["Gap"]) => open(g) && (picked[g.id] ?? (only ? g.id === only : g.state === "missing"));
  const chosen = gaps.filter(ticked).map((g) => g.id);
  const submit = (e: FormEvent) => { e.preventDefault(); start.mutate(chosen); };
  return (
    <form className="co-form" onSubmit={submit}>
      <fieldset className="co-gaps">
        <legend>Missing values</legend>
        {gaps.map((g) => (
          <div key={g.id}>
            <label><input type="checkbox" checked={ticked(g)} disabled={!open(g)} onChange={(e) => setPicked({ ...picked, [g.id]: e.target.checked })} />{g.label}</label>
            {!g.released && g.state === "missing" ? <p className="muted">An approver must release the schema {g.schema_name} first.</p> : <GapState gap={g} />}
          </div>
        ))}
      </fieldset>
      <div><p className="field-label">Read from</p><p className="co-file">{document.title}{document.title !== document.filename && <span className="muted"> {document.filename}</span>}</p></div>
      <p className="muted">All extracted values go to review first.</p>
      {start.isError && <p className="error-text" role="alert">{apiMessage(start.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={start.isPending || !chosen.length} aria-busy={start.isPending}>{`Extract ${chosen.length} ${chosen.length === 1 ? "value" : "values"}`}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
