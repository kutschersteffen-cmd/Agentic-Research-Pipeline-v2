import { useEffect, useRef, useState, type DragEvent } from "react";
import { createPortal } from "react-dom";
import { api } from "../api/client";
import { AskArpCard } from "../components/argus/AskArpCard";
import { FileImg } from "../components/FileLink";
import { SourcePanel, type ActiveSource } from "../components/SourcePanel";
import { DOC_ACCEPT, DOC_TYPES, companyOfFile, continueFilesLabel, docTypeLabel, docTypeOfFile, defaultReportingYear, readable, readingText, searchStatusText } from "../lib/argusFlow";
import type { ArgusFlow as Flow, FlowFile } from "../types";
import { errorDetail } from "../lib/barrier";
import { benchmarkHref } from "../features/data_hub/definitions/benchmarks/format";
import { Icon } from "../components/Icon";
import { GAP } from "../lib/gap";

const SOURCE_WORDS: Record<FlowFile["source"], string> = { upload: "Uploaded", filings: "Official filing", web: "Company website" };

/** A dropped file no company could be read from: the user picks one. `error`: an upload that failed, kept for another try. */
type Waiting = { file: File; company_id: string; error?: string };

/** The documents of a flow's confirmed companies, one table: each company's files, and a way to add more, to one company or
 * many at once by drag and drop. */
export function ArgusDocuments({ flow, busy, act, refresh }: {
  flow: Flow;
  busy: boolean;
  act: (fn: () => Promise<Flow | void>) => void;
  refresh: () => void;
}) {
  const [docType, setDocType] = useState(""); // "": read from each file's name
  const [source, setSource] = useState<"filings" | "filings_web">(flow.source === "filings_web" ? "filings_web" : "filings");
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [adding, setAdding] = useState("");
  const [skipped, setSkipped] = useState<string[]>([]);
  const manyFiles = useRef<HTMLInputElement>(null);
  const [hover, setHover] = useState<{ key: string; top: number; left: number } | null>(null);
  const [open, setOpen] = useState<ActiveSource | null>(null);
  const [over, setOver] = useState<string | null>(null); // the company under a dragged file, "" for the rest of the section
  const year = flow.reporting_year ?? defaultReportingYear(new Date());
  const running = flow.discovery && !["completed", "partially_completed", "failed", "cancelled"].includes(flow.discovery.status);
  const id = flow.flow_id;

  // a discovery run writes its files as it goes: read the flow again until the run ends
  useEffect(() => {
    if (!running) return;
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [running, refresh]);

  // fixed to the viewport and rendered on <body>: the table's scroll box would clip a preview placed inside it
  const showPreview = (key: string, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setHover({ key, top: Math.min(r.bottom + 6, window.innerHeight - 300), left: r.left });
  };
  const go = continueFilesLabel(flow.files);
  const real = flow.files.filter((f) => !f.duplicate_of);
  const kept = real.filter((f) => f.state === "kept").length;
  const needLook = real.filter((f) => !f.passes && f.state !== "removed").length;
  const noFile = flow.companies.filter((c) => !real.some((f) => f.company_id === c.company_id && f.state !== "removed")).length;
  const rawUrl = (f: FlowFile) => api.documentRawUrl(f.company_id, f.doc_type, f.filename);

  const send = (items: Waiting[]) =>
    act(async () => {
      let last: Flow | undefined;
      const failed: Waiting[] = [];
      for (const [i, w] of items.entries()) {
        if (items.length > 1) setAdding(`Adding ${i + 1} of ${items.length}…`);
        try {
          last = await api.uploadFlowDocument(id, w.company_id, docType || docTypeOfFile(w.file.name), w.file);
        } catch (e) {
          failed.push({ ...w, error: errorDetail(e as Error) }); // one bad file does not stop the others
        }
      }
      setAdding("");
      setWaiting((w) => [...w, ...failed]);
      return last;
    });
  /** Files for one company, or (without one) for whichever company each file's name points to. */
  const add = (files: File[], companyId?: string) => {
    if (busy || files.length === 0) return;
    const good = files.filter((f) => readable(f.name));
    setSkipped(files.filter((f) => !good.includes(f)).map((f) => f.name));
    const items = good.map((file) => ({ file, company_id: companyId ?? companyOfFile(file.name, flow.companies)?.company_id ?? "" }));
    setWaiting((w) => [...w, ...items.filter((x) => !x.company_id)]);
    const known = items.filter((x) => x.company_id);
    if (known.length) send(known);
  };
  const dropOn = (companyId: string) => ({
    onDragOver: (e: DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      if (!busy) setOver(companyId);
    },
    onDrop: (e: DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      setOver(null);
      add([...(e.dataTransfer?.files ?? [])], companyId || undefined);
    },
  });
  const before = new Map((flow.rows ?? []).map((r) => [r.company_id, r.extracted_before?.date]));
  const assigned = waiting.filter((w) => w.company_id);

  return (
    <div
      className={open ? "argus-docs stp-docs argus-docs-open" : "argus-docs stp-docs"}
      {...dropOn("")}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setOver(null)}
    >
      <div className="argus-docs-main">
        {flow.benchmark && (
          <p className="banner argus-desk-banner">
            From benchmark {flow.benchmark.name}. <a href={benchmarkHref(flow.benchmark.benchmark_id, 3)}>Back to the benchmark</a>
          </p>
        )}
        <p className="stp-strip" aria-label="Documents of this run">
          <span><b>{real.length}</b> {real.length === 1 ? "document" : "documents"}</span>
          <span><b>{kept}</b> kept</span>
          <span><b>{needLook}</b> {needLook === 1 ? "needs" : "need"} a look</span>
          <span><b>{noFile}</b> {noFile === 1 ? "company" : "companies"} without a file</span>
          <span className="stp-strip-end">{go.text}</span>
        </p>
        <div className="argus-docs-find" role="group" aria-label="Search for documents">
          <label className="field-label argus-year">
            Reporting year
            <input
              id="argus-reporting-year"
              type="number"
              min={1990}
              max={2100}
              defaultValue={year}
              key={year}
              disabled={busy}
              onBlur={(e) => {
                const y = Number(e.target.value);
                if (y && y !== year) act(() => api.patchArgusFlow(id, { reporting_year: y }));
              }}
            />
          </label>
          <label className="field-label">
            Search in
            <select id="argus-source" value={source} disabled={busy} onChange={(e) => setSource(e.target.value as typeof source)}>
              <option value="filings">Official filings</option>
              <option value="filings_web">Filings + company websites</option>
            </select>
          </label>
          {/* not disabled while a search runs: a search whose worker died stays "running", and the server refuses a live one */}
          <button
            type="button"
            className="secondary"
            disabled={busy} aria-busy={busy}
            onClick={() =>
              act(async () => {
                if (flow.source !== source) await api.patchArgusFlow(id, { source });
                return api.findFlowDocuments(id);
              })
            }
          ><Icon name="Search" />
            Find documents
          </button>
          {flow.discovery && (
            <span role="status" className="muted">
              {searchStatusText(flow.discovery.status, flow.files.length)} <a href="#/argus/runs">Run history</a>
            </span>
          )}
        </div>
        <div className="argus-drop" data-box="card" data-drop-active={over === "" ? "true" : undefined}>
          <p>
            <strong>Drop many documents here at once</strong>
            <span className="muted">ARP reads the company from each file name. You choose it for the rest.</span>
          </p>
          <label className="field-label">
            Type
            <select id="argus-upload-type" value={docType} onChange={(e) => setDocType(e.target.value)}>
              <option value="">From the file name</option>
              {DOC_TYPES.map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
          </label>
          <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => manyFiles.current?.click()}><Icon name="Upload" />Choose files</button>
          <input
            ref={manyFiles}
            className="visually-hidden"
            aria-label="Documents for many companies"
            tabIndex={-1}
            type="file"
            multiple
            accept={DOC_ACCEPT}
            disabled={busy}
            onChange={(e) => {
              const files = [...(e.target.files ?? [])];
              e.target.value = "";
              add(files);
            }}
          />
        </div>
        {adding && <p role="status" className="muted">{adding}</p>}
        {skipped.length > 0 && <p role="alert" className="error-text">Not added, only PDF, HTML, TXT and XLSX can be read: {skipped.join(", ")}</p>}
        <AskArpCard
          flowId={id}
          step={2}
          watch={`${flow.files.length}:${flow.companies.length}:${flow.discovery?.status ?? ""}`}
          disabled={busy}
          onAction={(a) => a.kind === "find_documents" && act(() => api.findFlowDocuments(id, a.company_id ?? undefined))}
        />
        {flow.files.length > 0 && (
          <div className="row-actions">
            <button type="button" className="secondary" disabled={busy} aria-busy={busy} onClick={() => act(() => api.decideFlowFiles(id, { all_that_pass: true }))}>
              Keep all that pass
            </button>
            <button type="button" className="secondary" disabled={busy || real.length === 0} aria-busy={busy} onClick={() => act(() => api.decideFlowFiles(id, { all: true, state: "removed" }))}><Icon name="Remove" />
              Remove all
            </button>
          </div>
        )}
        <div className="table-wrap argus-docs-table" tabIndex={0} role="region" aria-label="Documents by company">
          <table className="data-table stack-on-phone" aria-label="Files">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">Type</th>
                <th scope="col">Year</th>
                <th scope="col">Check</th>
                <th scope="col">In this extraction</th>
              </tr>
            </thead>
            {waiting.length > 0 && (
              <tbody aria-label="Documents without a company">
                <tr className="argus-doc-co argus-row-await">
                  <th scope="rowgroup" colSpan={5}>
                    <div>
                      <span className="await-text">Whose {waiting.length === 1 ? "document is this" : "documents are these"}?</span>
                      <button
                        type="button"
                        disabled={busy || assigned.length === 0}
                        aria-busy={busy}
                        onClick={() => {
                          setWaiting(waiting.filter((w) => !w.company_id));
                          send(assigned.map(({ file, company_id }) => ({ file, company_id })));
                        }}
                      >
                        {assigned.length ? `Add ${assigned.length} ${assigned.length === 1 ? "document" : "documents"}` : "Add documents"}
                      </button>
                    </div>
                  </th>
                </tr>
                {waiting.map((w, i) => (
                  <tr key={`${i}:${w.file.name}`} className="argus-row-await">
                    <td data-label="Document" className="argus-file">{w.file.name}</td>
                    <td data-label="Company" colSpan={2}>
                      <select
                        aria-label={`Company of ${w.file.name}`}
                        value={w.company_id}
                        disabled={busy}
                        onChange={(e) => setWaiting(waiting.map((x, j) => (j === i ? { file: x.file, company_id: e.target.value } : x)))}
                      >
                        <option value="">Choose a company…</option>
                        {flow.companies.map((c) => <option key={c.company_id} value={c.company_id}>{c.name}</option>)}
                      </select>
                    </td>
                    <td data-label="Check" className="await-text">{w.error ?? "No company in the file name"}</td>
                    <td data-label="In this extraction">
                      <button type="button" className="link-button" aria-label={`Leave out ${w.file.name}`} onClick={() => setWaiting(waiting.filter((_, j) => j !== i))}>Leave out</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
            {flow.companies.map((c) => {
              const mine = flow.files.filter((f) => f.company_id === c.company_id);
              const has = mine.some((f) => !f.duplicate_of && f.state !== "removed");
              const notes = (flow.register_notes ?? []).filter((n) => n.company_id === c.company_id && n.state !== "loaded" && !(n.state === "none" && n.doc_type === "sustainability_report"));
              return (
                <tbody key={c.company_id} aria-label={`Documents of ${c.name}`} data-drop-active={over === c.company_id ? "true" : undefined} {...dropOn(c.company_id)}>
                  <tr className="argus-doc-co">
                    <th scope="rowgroup" colSpan={5}>
                      <div>
                        <span>{c.name}</span>
                        {!has && <span className="await-text">No document yet</span>}
                        {before.get(c.company_id) && <span className="muted argus-doc-before">extracted {before.get(c.company_id)}</span>}
                        <button
                          type="button"
                          className="link-button"
                          disabled={busy}
                          aria-label={`${has ? "Add another document" : "Add a document"} for ${c.name}`}
                          onClick={(e) => (e.currentTarget.nextElementSibling as HTMLInputElement).click()}
                        >
                          {over === c.company_id ? "Release to add" : has ? "+ Add another document" : "+ Add a document"}
                        </button>
                        <input
                          className="visually-hidden"
                          aria-label={c.name}
                          tabIndex={-1}
                          type="file"
                          multiple
                          accept={DOC_ACCEPT}
                          disabled={busy}
                          onChange={(e) => {
                            const files = [...(e.target.files ?? [])];
                            e.target.value = "";
                            add(files, c.company_id);
                          }}
                        />
                      </div>
                    </th>
                  </tr>
                  {notes.length > 0 && (
                    <tr className="argus-doc-notes">
                      <td colSpan={5}>
                        {notes.map((n) => (
                          <p key={`${n.register}:${n.doc_type}:${n.state}`} className="await-text">
                            {n.message}
                            {n.link && <> <a href={n.link} target="_blank" rel="noreferrer">Open in the register</a></>}
                          </p>
                        ))}
                      </td>
                    </tr>
                  )}
                  {mine.map((f) => (
                    <tr key={f.key} className={f.passes ? undefined : "argus-row-await"}>
                      <td data-label="Document" className="argus-file">
                        <div>
                          {f.duplicate_of ? (
                            f.filename
                          ) : f.key.startsWith("doc:") ? (
                            // a filing with no local file: its source is another site, so it opens there, never through the app's signed-in fetch
                            f.raw_url ? <a href={f.raw_url} target="_blank" rel="noreferrer">{f.filename}</a> : f.filename
                          ) : (
                            <button
                              type="button"
                              className="link-button"
                              onMouseEnter={(e) => showPreview(f.key, e.currentTarget)}
                              onMouseLeave={() => setHover(null)}
                              onFocus={(e) => showPreview(f.key, e.currentTarget)}
                              onBlur={() => setHover(null)}
                              onClick={() => setOpen({ title: `${f.company_name}: ${f.filename}`, src: rawUrl(f) })}
                            >
                              {f.filename}
                            </button>
                          )}
                          {hover?.key === f.key && f.page_url &&
                            createPortal(
                              <span className="argus-file-preview" style={{ top: hover.top, left: hover.left }}>
                                <FileImg url={api.documentPageUrl(rawUrl(f), 1)} alt={`First page of ${f.filename}`} />
                              </span>,
                              document.body,
                            )}
                          <span className="xbrl-sub">{[SOURCE_WORDS[f.source], f.pages == null ? null : readingText(f)].filter(Boolean).join(GAP)}</span>
                        </div>
                      </td>
                      <td data-label="Type">{docTypeLabel(f.doc_type)}</td>
                      <td data-label="Year">{f.year ?? ""}</td>
                      <td data-label="Check" className={f.passes ? undefined : "await-text"}>{f.check}</td>
                      <td data-label="In this extraction">
                        {!f.duplicate_of && (
                          <span className="argus-keep">
                            <span className={`argus-state argus-state-${f.state ?? "undecided"}`}>{f.state === "kept" ? "Kept" : f.state === "removed" ? "Removed" : "Not decided"}</span>
                            {f.state !== "kept" && (
                              <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={() => act(() => api.decideFlowFiles(id, { keys: [f.key], state: "kept" }))}>
                                Keep
                              </button>
                            )}
                            {f.state !== "removed" && (
                              <button type="button" className="link-button" disabled={busy} aria-busy={busy} onClick={() => act(() => api.decideFlowFiles(id, { keys: [f.key], state: "removed" }))}>
                                Remove
                              </button>
                            )}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              );
            })}
          </table>
        </div>
      </div>
      {open && <SourcePanel source={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
