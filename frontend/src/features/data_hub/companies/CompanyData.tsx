import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { DOC_TYPES } from "../../../lib/argusFlow";
import type { DocType, S } from "../../../types";
import { CompanyLedger } from "./CompanyLedger";
import { useLedgerTab, useStoredFiles } from "./companyQueries";

/** The company's documents as plain lines: title, type, year, and whether a file is stored; a line without a file has an `Upload` action. */
function Documents({ head }: { head: S["LedgerHead"] }) {
  const qc = useQueryClient();
  const sources = useLedgerTab(head.id, "sources");
  const files = useStoredFiles(head.id);
  const [error, setError] = useState("");
  const docs = (sources.data?.content as S["SourcesContent"] | undefined)?.documents ?? [];
  const stored = new Set((files.data ?? []).map((f) => f.doc_type));

  async function upload(docType: string, file: File | undefined) {
    if (!file) return;
    setError("");
    try {
      await api.uploadDocument(head.id, docType as DocType, file);
      await qc.invalidateQueries({ queryKey: ["company-files", head.id] });
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (sources.isError) return <p className="error-text" role="alert">{sources.error.message}</p>;
  if (sources.data && docs.length === 0) return <p className="muted">No documents yet.</p>;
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
              <span className="muted mono">{[d.doc_type, d.published_at?.slice(0, 4)].filter(Boolean).join(" · ")}</span>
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
      </ul>
    </>
  );
}

/** The Data and documents tab: the ledger (its ten tabs as filter chips, `?tab=`), then the documents. */
export function CompanyData({ head, companyRef }: { head: S["LedgerHead"]; companyRef: string }) {
  return (
    <>
      <section className="wb-section">
        <h2>Ledger</h2>
        <a href={`#/companies/${encodeURIComponent(companyRef)}/history`}>Fact history, identifiers and review status</a>
        <CompanyLedger companyRef={companyRef} bare />
      </section>
      <section className="wb-section">
        <h2>Documents</h2>
        <Documents head={head} />
      </section>
    </>
  );
}
