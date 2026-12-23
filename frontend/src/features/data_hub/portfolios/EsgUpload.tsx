import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { announce } from "../../../lib/announce";
import { IntakeFailure } from "./IntakeFailure";
import { allPortfolioReads } from "./queries";

/** The month's ESG data for all companies, from one file. */
export function EsgUpload() {
  const [month, setMonth] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [provider, setProvider] = useState("default");
  const fileInput = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  const upload = useMutation({
    mutationFn: async (f: { file: File; month: string; provider: string }) => {
      const result = await api.uploadEsg(f);
      return result.status === "unchanged" ? "No change" : `ESG data written (${result.rows} companies)`;
    },
    onSuccess: (message) => {
      announce(message);
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
      void queryClient.invalidateQueries(allPortfolioReads);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (file) upload.mutate({ file, month, provider });
  };
  return (
    <form onSubmit={submit}>
      <h2>ESG file</h2>
      <div className="pf-fields">
        <label className="pf-field">File
          <input ref={fileInput} type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required />
        </label>
        <label className="pf-field">Month<input type="month" value={month} onChange={(e) => setMonth(e.target.value)} required /></label>
        <label className="pf-field">Provider<input value={provider} onChange={(e) => setProvider(e.target.value)} /></label>
      </div>
      <button type="submit" disabled={upload.isPending || !file || !month}>{upload.isPending ? "Uploading…" : "Upload ESG data"}</button>
      {upload.data && <p role="status">{upload.data}</p>}
      {upload.error && <IntakeFailure error={upload.error} />}
    </form>
  );
}
