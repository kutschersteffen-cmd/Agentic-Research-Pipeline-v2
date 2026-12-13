import { useRef, useState } from "react";

/** Where reports are dropped or browsed for: hands every file to `onFiles`; the API refuses the wrong types. */
export function FileDropZone({ onFiles, disabled, compact }: { onFiles: (files: File[]) => void; disabled?: boolean; compact?: boolean }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const send = (list: FileList | null) => { if (list?.length && !disabled) onFiles([...list]); };
  const cls = ["desk-drop", compact && "compact", over && "drag-over"].filter(Boolean).join(" ");
  return (
    <div
      role="group"
      aria-label="Upload documents"
      className={cls}
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
      onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}
    >
      <h2>Upload documents</h2>
      <p>Drop reports here, from any companies</p>
      <p className="muted">
        PDF, Word or Excel · or <button type="button" className="link-button" disabled={disabled} onClick={() => input.current?.click()}>browse</button>
      </p>
      <input ref={input} type="file" multiple hidden onChange={(e) => { send(e.target.files); e.target.value = ""; }} />
    </div>
  );
}
