import { useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/themeLayers";

type Listing = { documents: { doc_type: string; filename: string }[]; registered: { local_path?: string | null; title?: string | null }[] };

/** The server's annual-report type (`DocType.ANNUAL_REPORT_10K`); a Theme Lab filing stays a 10-K, not the project kind `annual_report`. */
const ATTACHED_DOC_TYPE = "10-K";

const basename = (path: string) => path.split(/[\\/]/).pop() ?? path;

/** Step 3's Filing Document cell: the company's stored filing, and Attach PDF to add one (spec theme-lab-real-data, AC-26, AC-27). */
export function ThemeLabFilingCell({ companyId, name, readOnly, lookUp }: { companyId: string; name: string; readOnly: boolean; lookUp: boolean }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const key = ["rd-lab-company-documents", companyId];
  const listing = useQuery({ queryKey: key, enabled: lookUp, queryFn: async () => (await api.listDocuments(companyId)) as Listing });
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadDocument(companyId, ATTACHED_DOC_TYPE, file),
    onSuccess: ({ path }) => {
      qc.setQueryData<Listing>(key, (old) => ({
        registered: old?.registered ?? [],
        documents: [...(old?.documents ?? []), { doc_type: ATTACHED_DOC_TYPE, filename: basename(path) }],
      }));
      void qc.invalidateQueries({ queryKey: key });
    },
  });
  const stored = listing.data?.documents ?? [];
  const file = (stored.find((d) => d.doc_type === ATTACHED_DOC_TYPE) ?? stored[0])?.filename ?? basename(listing.data?.registered[0]?.local_path ?? "");
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" }}>
      {file && !upload.isError && <span style={{ fontSize: 12 }}>{file}</span>}
      {!lookUp && !file && <span className="muted" style={{ fontSize: 11 }}>filing not checked</span>}
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        aria-label={`Attach PDF for ${name}`}
        style={{ display: "none" }}
        onChange={(e) => {
          const picked = e.target.files?.[0];
          if (picked) upload.mutate(picked);
          e.target.value = "";
        }}
      />
      <button type="button" className="tl-pd-btn" disabled={readOnly || upload.isPending} onClick={() => input.current?.click()}>
        {upload.isPending ? "Uploading…" : file ? "+ Attach another PDF" : "+ Attach PDF"}
      </button>
      {upload.isError && <span role="alert" style={{ fontSize: 12 }}>{errorDetail(upload.error)}</span>}
    </div>
  );
}
