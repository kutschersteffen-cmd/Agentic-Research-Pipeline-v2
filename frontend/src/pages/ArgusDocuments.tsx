import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api/client";
import { FileImg } from "../components/FileLink";
import { SourcePanel, type ActiveSource } from "../components/SourcePanel";
import { DOC_TYPES, continueFilesLabel, docTypeLabel, previousYear, readingText, searchStatusText } from "../lib/argusFlow";
import type { ArgusFlow as Flow, FlowFile } from "../types";
import { benchmarkHref } from "../features/data_hub/definitions/benchmarks/format";

const SOURCE_WORDS: Record<FlowFile["source"], string> = { upload: "Uploaded", filings: "Official filing", web: "Company website" };

/** The documents under the companies of an Argus flow: one line per company, its files as plain line items below it.
 * A company with no usable file shows how to get one; the others show nothing to do. */
export function ArgusDocuments({ flow, busy, act, refresh }: {
  flow: Flow;
  busy: boolean;
  act: (fn: () => Promise<Flow | void>) => void;
  refresh: () => void;
}) {
  const [docType, setDocType] = useState("10-K");
  const [hover, setHover] = useState<{ key: string; top: number; left: number } | null>(null);
  const [open, setOpen] = useState<ActiveSource | null>(null);
  const year = flow.reporting_year ?? previousYear(new Date());
  const running = flow.discovery && !["completed", "partially_completed", "failed", "cancelled"].includes(flow.discovery.status);
  const id = flow.flow_id;

  // a discovery run writes its files as it goes: read the flow again until the run ends
  useEffect(() => {
    if (!running) return;
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [running, refresh]);

  // fixed to the viewport and rendered on <body>: a scroll box would clip a preview placed inside it
  const showPreview = (key: string, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setHover({ key, top: Math.min(r.bottom + 6, window.innerHeight - 300), left: r.left });
  };
  const go = continueFilesLabel(flow.files);
  const real = flow.files.filter((f) => !f.duplicate_of);
  const kept = real.filter((f) => f.state === "kept").length;
  const needLook = real.filter((f) => !f.passes && f.state !== "removed").length;
  const usable = (companyId: string) => real.some((f) => f.company_id === companyId && f.passes && f.state !== "removed");
  const missing = flow.companies.filter((c) => !usable(c.company_id));
  const noFile = flow.companies.filter((c) => !real.some((f) => f.company_id === c.company_id && f.state !== "removed")).length;
  const rawUrl = (f: FlowFile) => api.documentRawUrl(f.company_id, f.doc_type, f.filename);
  // the search reads the flow's source: set it, then search one company or all
  const find = (source: "filings" | "filings_web", companyId?: string) =>
    act(async () => {
      if (flow.source !== source) await api.patchArgusFlow(id, { source });
      return api.findFlowDocuments(id, companyId);
    });

  const fileLine = (f: FlowFile) => (
    <li key={f.key} className="docs-file">
      <span className="argus-file">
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
      </span>
      <span className="muted">{docTypeLabel(f.doc_type)}{f.year ? ` · ${f.year}` : ""} · {SOURCE_WORDS[f.source]}</span>
      <span className={f.passes ? "muted" : "await-text"}>{f.check}</span>
      <span className="muted">{f.pages != null && readingText(f)}</span>
      {!f.duplicate_of && (
        <span className="docs-keep">
        <label>
          <input
            type="checkbox"
            checked={f.state === "kept"}
            disabled={busy}
            onChange={(e) => act(() => api.decideFlowFiles(id, { keys: [f.key], state: e.target.checked ? "kept" : "removed" }))}
          />
          Keep
        </label>
          <span className="muted">{f.state === "kept" ? "kept" : f.state === "removed" ? "removed" : "not decided"}</span>
        </span>
      )}
    </li>
  );

  return (
    <div className={open ? "argus-docs stp-docs argus-docs-open" : "argus-docs stp-docs"}>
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
        <div className="docs-bar">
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
          {flow.files.length > 0 && (
            <button type="button" className="secondary" disabled={busy} onClick={() => act(() => api.decideFlowFiles(id, { all_that_pass: true }))}>
              Keep all that pass
            </button>
          )}
          {missing.length > 1 && (
            <span className="row-actions">
              <button type="button" className="link-button" disabled={busy || !!running} onClick={() => find("filings")}>Find all in filings</button>
              <button type="button" className="link-button" disabled={busy || !!running} onClick={() => find("filings_web")}>Find all in filings + websites</button>
            </span>
          )}
          {real.length > 0 && (
            <a className="docs-desk" href={`#/argus/desk?flow=${encodeURIComponent(id)}`}>Ask these documents in Research Desk →</a>
          )}
        </div>
        {flow.discovery && (
          <p role="status" className="muted">
            {searchStatusText(flow.discovery.status, flow.files.length)} <a href="#/argus/runs">Run history</a>
          </p>
        )}
        {flow.companies.length === 0 ? (
          <p className="muted">Add companies above, then their documents show here.</p>
        ) : (
          <>
          <label className="docs-type">
            Type of uploaded files
            <select id="argus-upload-type" value={docType} onChange={(e) => setDocType(e.target.value)}>
              {DOC_TYPES.map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
            <span className="muted">applies to the files you upload below</span>
          </label>
          <ul className="docs-list" aria-label="Documents by company">
            {flow.companies.map((c) => {
              const mine = flow.files.filter((f) => f.company_id === c.company_id);
              const none = !usable(c.company_id);
              return (
                <li key={c.company_id} className="docs-company">
                  <div className="docs-co-line">
                    <span className="docs-co">{c.name}</span>
                    <span className="row-actions">
                      {none && (
                        <>
                          <button type="button" className="link-button" disabled={busy || !!running} aria-label={`Find ${c.name} in filings`} onClick={() => find("filings", c.company_id)}>Find in filings</button>
                          <button type="button" className="link-button" disabled={busy || !!running} aria-label={`Find ${c.name} in filings and websites`} onClick={() => find("filings_web", c.company_id)}>Filings + websites</button>
                        </>
                      )}
                      {/* a company that has a file keeps one quiet way to add another (a sustainability report next to the annual report) */}
                      <button type="button" className="link-button" disabled={busy} aria-label={`${none ? "Upload file" : "Add another file"} for ${c.name}`} onClick={() => document.getElementById(`argus-upload-${c.company_id}`)?.click()}>{none ? "Upload file" : "Add another file"}</button>
                      <input
                        id={`argus-upload-${c.company_id}`}
                        className="visually-hidden"
                        aria-label={c.name}
                        tabIndex={-1}
                        type="file"
                        accept=".pdf,.html,.htm,.txt,.xlsx"
                        disabled={busy}
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          e.target.value = "";
                          if (file) act(() => api.uploadFlowDocument(id, c.company_id, docType, file));
                        }}
                      />
                    </span>
                  </div>
                  {mine.length > 0 ? <ul className="docs-files">{mine.map(fileLine)}</ul> : <p className="muted docs-none">No document yet.</p>}
                </li>
              );
            })}
          </ul>
          </>
        )}
      </div>
      {open && <SourcePanel source={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
