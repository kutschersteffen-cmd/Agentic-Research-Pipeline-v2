import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/barrier";
import { readRefused, uploadFiles, type RefusedFile } from "../../lib/deskUploads";
import type { DeskCompanies, DeskUpload } from "../../types";
import { FileDropZone } from "./FileDropZone";

const PICK_COMPANY = "Pick the company to save this report under.";

/** One upload's status, its detected company and the save button. */
function UploadRow({ chatId, upload, onSaved }: { chatId: string; upload: DeskUpload; onSaved: (u: DeskUpload) => void }) {
  const [message, setMessage] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<DeskCompanies["items"]>([]);
  const latest = useRef(0); // only the newest search's answer is shown

  useEffect(() => {
    if (!picking) return;
    const n = ++latest.current;
    api.listDeskCompanies(q, 8, true).then((r) => { if (n === latest.current) setHits(r.items); }, () => { if (n === latest.current) setHits([]); });
  }, [picking, q]);

  const save = async (companyId?: string) => {
    try {
      onSaved(await api.saveDeskUpload(chatId, upload.id, companyId));
      setMessage(null);
      setPicking(false);
    } catch (err) {
      const detail = errorDetail(err as Error);
      setMessage(detail);
      setPicking(detail === PICK_COMPANY || picking);
    }
  };

  return (
    <li>
      <span className="desk-upload-name">{upload.filename}</span>
      {upload.status === "reading" && <span className="desk-upload-reading">Reading</span>}
      {upload.status === "ready" && !upload.saved_company_id && <span>Ready</span>}
      {upload.status === "failed" && <span className="desk-upload-failed">Failed: {upload.error}</span>}
      {upload.status === "ready" && (upload.saved_company_id ? (
        <span>Saved to {upload.saved_company_name ?? upload.saved_company_id}</span>
      ) : (
        <>
          {upload.detected_company_name ? <span>Company found: {upload.detected_company_name}</span> : <span className="desk-upload-warn">Company not found</span>}
          <button type="button" className="secondary" onClick={() => save()}>Save to the company</button>
        </>
      ))}
      {message && <p className="error-text" role="alert">{message}</p>}
      {picking && (
        <div className="desk-upload-pick">
          <input type="search" aria-label="Find the company" placeholder="Find the company" value={q} onChange={(e) => setQ(e.target.value)} />
          <ul>
            {hits.map((c) => <li key={c.company_id}><button type="button" className="link-button" onClick={() => save(c.company_id)}>{c.name}</button></li>)}
          </ul>
        </div>
      )}
    </li>
  );
}

/** The chat's Uploads section (shown once there is an upload or a refused file) and its drop zone. */
export function ChatUploads({ chatId, onUploaded }: { chatId: string; onUploaded: () => void }) {
  const [rows, setRows] = useState<DeskUpload[]>([]);
  const [refused, setRefused] = useState<RefusedFile[]>(() => readRefused(chatId));
  const [round, setRound] = useState(0); // bumped after each drop: read the list again
  const [error, setError] = useState<string | null>(null);

  // Read the list; while an upload is still being read, again every 2 seconds.
  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    const read = async () => {
      try {
        const list = await api.listDeskUploads(chatId);
        if (stopped) return;
        setRows(list);
        setError(null);
        if (list.some((u) => u.status === "reading")) timer = window.setTimeout(read, 2000);
      } catch (err) {
        if (!stopped) setError(errorDetail(err as Error));
      }
    };
    read();
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [chatId, round]);

  const drop = async (files: File[]) => {
    await uploadFiles(Number(chatId), files);
    setRefused(readRefused(chatId));
    setRound((n) => n + 1);
    onUploaded(); // the chat's scope now holds the new uploads
  };

  const replace = (u: DeskUpload) => setRows((all) => all.map((x) => (x.id === u.id ? u : x)));

  return (
    <>
      {(rows.length > 0 || refused.length > 0) && (
        <section className="desk-uploads" aria-labelledby="desk-uploads-h">
          <h2 id="desk-uploads-h">Uploads</h2>
          {error && <p className="error-text" role="alert">{error}</p>}
          <ul>
            {rows.map((u) => <UploadRow key={u.id} chatId={chatId} upload={u} onSaved={replace} />)}
            {refused.map((r, i) => <li key={`refused-${i}`}><span className="desk-upload-name">{r.filename}</span><span className="desk-upload-failed">{r.detail}</span></li>)}
          </ul>
          <p className="muted">Uploads stay with this chat for 30 days. Save them to the company to keep them.</p>
        </section>
      )}
      <FileDropZone onFiles={drop} />
    </>
  );
}
