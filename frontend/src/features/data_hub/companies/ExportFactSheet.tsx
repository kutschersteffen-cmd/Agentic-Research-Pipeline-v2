import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { factSheet } from "./api";
import "./companyPanel.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

const FORMATS: [format: string, label: string][] = [["pptx", "PowerPoint"], ["docx", "Word"], ["pdf", "PDF"], ["xlsx", "Excel"]];

/** The panel behind `Export fact sheet` (spec company-page, slice 4): what Overview says, as a file. */
export function ExportFactSheet({ companyId, name, onCancel }: { companyId: string; name: string; onCancel: () => void }) {
  const [format, setFormat] = useState("pptx");
  const download = useMutation({ mutationFn: (f: string) => factSheet(companyId, f, `${name} fact sheet.${f}`) });
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); download.mutate(format); }}>
      <p>What Overview shows, on one page. The <a href={`#/reports?report=company&company=${encodeURIComponent(companyId)}`}>full company report</a> also lists the votes, the engagements and every year.</p>
      <fieldset>
        <legend>Format</legend>
        {FORMATS.map(([id, label]) => <label key={id}><input type="radio" name="format" checked={format === id} onChange={() => setFormat(id)} />{label}</label>)}
      </fieldset>
      {download.isError && <p className="error-text" role="alert">{apiMessage(download.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={download.isPending} aria-busy={download.isPending}><Icon name="Download" />Download</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
