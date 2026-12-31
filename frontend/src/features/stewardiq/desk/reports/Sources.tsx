import { useState } from "react";
import { DayField } from "../../../../components/DayField";
import { Icon } from "../../../../components/Icon";
import { detailOf } from "../../../../lib/board";
import { dateText } from "../../../../lib/runs";
import { plural } from "../figures/content.ts";
import { useDocumentChange, useReportDocuments, type NewDocument } from "./api";
import { Words } from "./Words";
import { DOCUMENT_KINDS, kindOfFile, type DocumentKind, type Report, type ReportDocument } from "./reports";
import { lastError } from "../../../../lib/storing";

/** What has to be said about a chosen file before it is stored. */
function Upload({ file, busy, onSave, onCancel }: { file: File; busy: boolean; onSave: (document: NewDocument) => void; onCancel: () => void }) {
  const [kind, setKind] = useState(kindOfFile(file.name));
  const [day, setDay] = useState("");
  return (
    <form className="uk-upload" onSubmit={(e) => { e.preventDefault(); onSave({ file, kind, day }); }}>
      <b>{file.name}</b>
      <label>What it is
        <select value={kind} onChange={(e) => setKind(e.target.value as DocumentKind)}>{Object.entries(DOCUMENT_KINDS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
      </label>
      <label>Date of the document <DayField required value={day} onChange={setDay} /></label>
      <span className="wg-actions"><button type="submit" className="btn-primary" disabled={busy} aria-busy={busy}><Icon name="Save" />{busy ? "Reading…" : "Add"}</button><button type="button" className="wg-button" disabled={busy} onClick={onCancel}>Cancel</button></span>
    </form>
  );
}

function DocumentRow({ document: d, year, onRemove }: { document: ReportDocument; /** Of the report. */ year: number; onRemove: (() => void) | null }) {
  const [asking, setAsking] = useState(false);
  return (
    <tr>
      <td>{d.name}{d.pages && <small>{plural(d.pages, "page")}</small>}{d.kind === "last_report" && d.day >= `${year}-12-31` && <small className="dk-amber">Not read for {year}: an earlier report has a date before 31 December {year}</small>}</td>
      <td>{d.kind ? DOCUMENT_KINDS[d.kind] : <a href="#/agent?mode=rfp">Kept in the RFP answers</a>}</td>
      <td className="dk-day">{dateText(d.day)}</td>
      <td className="uk-remove">{onRemove && (asking
        ? <span className="wg-actions"><button type="button" className="wg-button" onClick={onRemove}>Remove it</button><button type="button" className="wg-button" onClick={() => setAsking(false)}>Keep</button></span>
        : <button type="button" className="link-button" aria-label={`Remove ${d.name}`} onClick={() => setAsking(true)}>Remove</button>)}</td>
    </tr>
  );
}

/** What ARP reads when it writes: our documents, the approved answers and the record of the year. */
export function Sources({ report, mayChange }: { report: Report; mayChange: boolean }) {
  const found = useReportDocuments();
  const { add, remove } = useDocumentChange();
  const [files, setFiles] = useState<File[]>([]);
  const [over, setOver] = useState(false);
  const take = (list: FileList | null) => {
    const chosen = [...(list ?? [])]; // copied now: the browser empties the list when the field is cleared
    setFiles((waiting) => [...waiting, ...chosen]);
  };
  const record = report.sections.filter((s) => s.from_record && (s.key === "principle_3" || s.key === "principle_4"));
  const documents = found.data?.documents ?? [];
  const failed = lastError(add, remove) ?? found.error;
  return (
    <div className="uk-sources">
      {mayChange && (
        <div className="uk-drop" data-over={over || undefined} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); }}>
          <label className="wg-button"><Icon name="Upload" />Add documents<input type="file" className="visually-hidden" multiple accept=".pdf,.docx" onChange={(e) => { take(e.target.files); e.target.value = ""; }} /></label>
          <p>Earlier reports, your stewardship statement, policies and texts about activities. PDF or Word.</p>
        </div>
      )}
      {files.slice(0, 1).map((file) => <Upload key={`${file.name}-${file.size}-${file.lastModified}`} file={file} busy={add.isPending} onCancel={() => { add.reset(); setFiles((f) => f.slice(1)); }} onSave={(d) => add.mutate(d, { onSuccess: () => setFiles((f) => f.slice(1)) })} />)}
      {files.length > 1 && <small>{plural(files.length - 1, "more file")} to describe</small>}
      {failed && <p className="error-text" role="alert">{detailOf(failed)}</p>}
      <div className={documents.length > 8 ? "scroll-box" : undefined}>
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Source</th><th scope="col">What it is</th><th scope="col">Date</th><th scope="col"><span className="visually-hidden">Remove</span></th></tr></thead>
          <tbody>
            {documents.map((d) => <DocumentRow key={`${d.from}-${d.id}`} document={d} year={report.year} onRemove={mayChange && d.from === "report" ? () => remove.mutate(d.id) : null} />)}
            {found.data && <tr><td>{plural(found.data.approved_answers, "approved answer")}</td><td><a href="#/agent?mode=rfp">Kept in the RFP answers</a></td><td className="dk-day">—</td><td /></tr>}
          </tbody>
        </table>
      </div>
      <section>
        <h3>From the record of {report.year}</h3>
        {record.map((s) => <p key={s.key}>{s.text}</p>)}
      </section>
      <Words mayChange={mayChange} />
      <p className="muted">An earlier report is shown beside the new text and gives the style. ARP takes no facts from it for the parts written every year.</p>
    </div>
  );
}
