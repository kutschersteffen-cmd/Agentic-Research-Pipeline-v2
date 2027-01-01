import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { DOC_TYPES } from "../../../lib/argusFlow";
import type { DocType, S } from "../../../types";
import { useStoredFiles } from "./companyQueries";
import { apiMessage } from "../../../lib/apiError";
import { GAP } from "../../../lib/gap";

/** The company's documents as plain lines: title, type, year, and whether a file is stored; a line without a file has an `Upload` action. A stored file that no document names is listed too. */
export function CompanyDocuments({ companyId, docs }: { companyId: string; docs: S["SourcesContent"]["documents"] }) {
  const qc = useQueryClient();
  const files = useStoredFiles(companyId);
  const [error, setError] = useState("");
  const stored = new Set((files.data ?? []).map((f) => f.doc_type));
  const named = new Set(docs.map((d) => d.doc_type));
  const onlyFiles = (files.data ?? []).filter((f) => !named.has(f.doc_type));

  async function upload(docType: string, file: File | undefined) {
    if (!file) return;
    setError("");
    try {
      await api.uploadDocument(companyId, docType as DocType, file);
      await qc.invalidateQueries({ queryKey: ["company-files", companyId] });
    } catch (err) {
      setError(apiMessage(err));
    }
  }

  return (
    <>
      {error && <p className="error-text" role="alert">{error}</p>}
      <ul className="wb-lines">
        {docs.map((d) => {
          const has = stored.has(d.doc_type);
          const uploadable = files.isSuccess && !has && DOC_TYPES.some(([code]) => code === d.doc_type);
          return (
            <li key={d.doc_id}>
              <span>{d.title}</span>
              <span className="muted mono">{[d.doc_type, d.published_at?.slice(0, 4)].filter(Boolean).join(GAP)}</span>
              <span className="muted">{files.isSuccess ? (has ? "file stored" : "no file stored") : ""}</span>
              {uploadable && (
                <label className="wb-action">
                  Upload
                  <input type="file" className="visually-hidden" aria-label={`Upload a file for ${d.title}`} onChange={(e) => void upload(d.doc_type, e.target.files?.[0])} />
                </label>
              )}
            </li>
          );
        })}
        {onlyFiles.map((f) => <li key={`${f.doc_type}/${f.filename}`}><span>{f.filename}</span><span className="muted mono">{f.doc_type}</span><span className="muted">file stored</span></li>)}
      </ul>
    </>
  );
}
