import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { when } from "../../../lib/runs";
import { IntakeFailure } from "../portfolios/IntakeFailure";
import { readAgain } from "./queries";
import { plural } from "./Shared";

/** Loads a Security Master file the way it works before the first released state; the wizard of the Feeds page takes its place. */
export function LoadMasterPanel({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const queryClient = useQueryClient();
  const last = useQuery({ queryKey: ["security-master", "status"], queryFn: api.securityMasterStatus }).data?.last_load;
  const load = useMutation({ mutationFn: api.uploadSecurityMaster, onSettled: () => readAgain(queryClient) });
  return (
    <SidePanel title="Load a Security Master file" tab="File" onClose={onClose}>
      <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); if (file) load.mutate(file); }}>
        {last && <p className="muted">{`Last load ${when(last.at)}: ${last.status === "ok" ? "loaded" : "rejected"}, ${last.detail}`}</p>}
        <p>CSV or Excel, one row per identifier set. The file replaces the one before, which is archived. One wrong row rejects the whole file. Approvers only.</p>
        <p><FileLink url={api.securityMasterTemplateUrl()} name="security-master-template.csv">Download the template</FileLink></p>
        <label className="wg-field">File<input type="file" accept=".csv,.xlsx" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
        <div className="wg-actions sm-actions">
          <button type="submit" className="wg-done" disabled={!file || load.isPending} aria-busy={load.isPending}>Load file</button>
          <button type="button" className="wg-button" onClick={onClose}>Cancel</button>
        </div>
        {load.data && <p role="status">{`Loaded ${plural(load.data.identifiers, "identifier")} of ${plural(load.data.issuers, "company", "companies")}. Load the holdings again to match them.`}</p>}
        {load.error && <IntakeFailure error={load.error} />}
      </form>
    </SidePanel>
  );
}
