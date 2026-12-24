import { Fragment, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DataHubHead } from "../components/DataHubHead";
import { FileLink } from "../components/FileLink";
import { api } from "../api/client";
import { ConfidenceBadge } from "../components/ConfidenceBadge";
import { ExtractionResultsTable, FieldDetail } from "../components/ExtractionResults";
import { useSourcePanel } from "../components/SourceSplit";
import { isTrialRun, when } from "../lib/runs";
import type {
  CachedDocumentDetail,
  CachedDocumentRow,
  CompanyDirectoryEntry,
  CompanyDocumentRow,
  DocumentPassages,
  ExtractionRecord,
  ReviewDecision,
  ReviewStates,
  RunManifest,
} from "../types";
import { docTypeLabel } from "../lib/argusFlow";
import { recordFieldNames } from "../lib/corrections";
import { companyIdText } from "../lib/fieldNames";
import { activatable } from "../lib/activatable";
import { RowToggle } from "../components/RowToggle";
import { useMe } from "../lib/reviewer";
import { SignedInAs } from "../components/SignedInAs";
import { rowWalkthroughHref } from "../lib/walkthrough";
import { passageLabel, passageSummary } from "../lib/passages";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";
import { apiMessage } from "../lib/apiError";

/** What read the file, out of the list of tools a parser version names: "docling 2.140.0". The whole list is the cell's tooltip. */
const parserName = (version: string) => (/\b(docling|esef|trafilatura)=([\d.]+)/.exec(version)?.slice(1, 3).join(" ")) ?? version;

const SUB_TABS = [
  { id: "results", label: "Run results" },
  { id: "by_company", label: "By company" },
  { id: "parsed", label: "Parsed documents" },
] as const;

export function DataLibrary({ initialTab = "results" }: { initialTab?: (typeof SUB_TABS)[number]["id"] }) {
  const [sub, setSub] = useState<(typeof SUB_TABS)[number]["id"]>(initialTab);

  return (
    <div className="page scr-page scr-flat">
      <DataHubHead title={initialTab === "parsed" ? "Documents" : "Data Library"} lead="Browse every stored extraction result and every cached document text, across all companies and runs." />
      <nav className="seg">
        {SUB_TABS.map((t) => (
          <button key={t.id} className={t.id === sub ? "nav-tab active" : "nav-tab"} aria-pressed={t.id === sub} onClick={() => setSub(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
      {sub === "results" && <RunResultsView />}
      {sub === "by_company" && <CompanyResultsView />}
      {sub === "parsed" && <ParsedDocumentsView />}
    </div>
  );
}

// --- Run results: pick any past extraction run and view it -----------------

function RunResultsView() {
  const [listed, setRuns] = useState<RunManifest[] | null>(null);
  const runs = listed ?? [];
  const [runId, setRunId] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const reviewer = useMe()?.name ?? "";
  const [error, setError] = useState<string | null>(null);
  const { open: setActiveSource, close: closeSource } = useSourcePanel();

  const [extractionResults, setExtractionResults] = useState<ExtractionRecord[]>([]);
  const [extractionReviewDecisions, setExtractionReviewDecisions] = useState<Record<string, ReviewDecision>>({});
  const [extractionStates, setExtractionStates] = useState<ReviewStates>({});

  useEffect(() => {
    (async () => {
      const res = (await api.listRuns("extraction")) as { runs: RunManifest[] };
      setRuns(res.runs);
      setRunId("");
      setExpanded(null);
      closeSource();
    })();
  }, [closeSource]);

  async function loadResults(id: string = runId) {
    if (!id) return;
    setError(null);
    setExpanded(null);
    try {
      const res = (await api.getExtractionResults(id)) as { results: ExtractionRecord[] };
      setExtractionResults(res.results);
      const decisionsRes = (await api.getExtractionReviewDecisions(id)) as { decisions: Record<string, ReviewDecision>; states: ReviewStates };
      setExtractionReviewDecisions(decisionsRes.decisions);
      setExtractionStates(decisionsRes.states);
    } catch (err) {
      setError(apiMessage(err));
    }
  }

  return (
    <div>
      <section className="wb-section">
        <label className="field-label">
          Run
          <select
            value={runId}
            onChange={(e) => {
              setRunId(e.target.value);
              loadResults(e.target.value);
            }}
          >
            <option value="">Select a run...</option>
            {runs.map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.run_id} — {when(r.created_at)} ({r.completed_count}/{r.company_count} companies){isTrialRun(r) ? " · trial" : ""}
              </option>
            ))}
          </select>
        </label>
        {listed?.length === 0 && <p className="muted">No extraction runs recorded yet.</p>}
        {runId && (
          <div className="toolbar">
            <button onClick={() => loadResults()}><Icon name="Refresh" />Refresh</button>
            <FileLink url={api.exportRunCsvUrl(runId)} name={`${runId}.csv`}>
              Export CSV
            </FileLink>
            <SignedInAs compact />
          </div>
        )}
        {error && <p className="error-text" role="alert">{error}</p>}
      </section>

      {runId && extractionResults.length > 0 && (
        <ExtractionResultsTable
          results={extractionResults}
          runId={runId}
          expanded={expanded}
          onToggleExpanded={(companyId) => setExpanded(expanded === companyId ? null : companyId)}
          reviewDecisions={extractionReviewDecisions}
          states={extractionStates}
          reviewer={reviewer}
          onReviewDone={() => loadResults()}
          onOpenSource={setActiveSource}
          trial={isTrialRun(runs.find((r) => r.run_id === runId))}
        />
      )}
    </div>
  );
}

// --- By company: every result this one company has ever had, across
// every run of a type (not just the latest) -- read-only (review actions
// stay on Run results / Review Queue, which are already scoped to one run
// each; a single company's rows here can span several runs at once) ------

function CompanyResultsView() {
  const [companies, setCompanies] = useState<CompanyDirectoryEntry[]>([]);
  const [companyId, setCompanyId] = useState("");
  const [extractionRecords, setExtractionRecords] = useState<ExtractionRecord[]>([]);
  const [documents, setDocuments] = useState<CompanyDocumentRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { open: setActiveSource, close: closeSource } = useSourcePanel();

  useEffect(() => {
    (async () => {
      const res = (await api.listKnownCompanies("extraction")) as { companies: CompanyDirectoryEntry[] };
      setCompanies(res.companies);
      setCompanyId("");
      setExtractionRecords([]);
      setDocuments([]);
      closeSource();
    })();
  }, [closeSource]);

  async function load(id: string) {
    if (!id) return;
    setError(null);
    try {
      const res = (await api.getExtractionResultsForCompany(id)) as { results: ExtractionRecord[] };
      setExtractionRecords(res.results);
      const docsRes = (await api.listDocuments(id)) as { documents: CompanyDocumentRow[] };
      setDocuments(docsRes.documents);
    } catch (err) {
      setError(apiMessage(err));
    }
  }

  return (
    <div>
      <section className="card">
        <label className="field-label">
          Company
          <select
            value={companyId}
            onChange={(e) => {
              setCompanyId(e.target.value);
              load(e.target.value);
            }}
          >
            <option value="">Select a company...</option>
            {companies.map((c) => (
              <option key={c.company_id} value={c.company_id}>
                {c.name ?? c.company_id}{c.ticker ? ` (${c.ticker})` : ""} — {c.company_id}
              </option>
            ))}
          </select>
        </label>
        {companies.length === 0 && <p className="muted">No extraction results recorded for any company yet.</p>}
        {error && <p className="error-text" role="alert">{error}</p>}
      </section>

      {companyId && documents.length > 0 && (
        <section className="card">
          <h2>Source documents on file</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Doc type</th>
                  <th>File</th>
                  <th>Size</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((d, i) => (
                  <tr key={i}>
                    <td>{d.doc_type}</td>
                    <td>
                      <FileLink open url={api.documentRawUrl(companyId, d.doc_type, d.filename)} name={d.filename}>
                        {d.filename}
                      </FileLink>
                    </td>
                    <td>{Math.round(d.size_bytes / 1024)} KB</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {companyId && extractionRecords.length === 0 && (
        <p className="muted">No extraction results recorded for this company yet.</p>
      )}
      {companyId && extractionRecords.length > 0 && (
        <>
          {extractionRecords.map((r) => {
            const names = recordFieldNames(r);
            return (
              <section className="card" key={r.run_id}>
                <h2>Run {r.run_id} — {when(r.generated_at)}</h2>
                <p>
                  <ConfidenceBadge value={r.overall_confidence} /> {r.needs_review && <span className="badge badge-low">needs review</span>}
                </p>
                {r.fields.map((f) => (
                  <FieldDetail key={f.field_id} field={f} fieldNames={names} walkthroughHref={rowWalkthroughHref(r.run_id, r, f)} onOpenSource={setActiveSource} />
                ))}
              </section>
            );
          })}
        </>
      )}
    </div>
  );
}

// --- Parsed documents: every cached Docling parse this instance holds,
// enriched with company/doc_type/title when the source document is
// registered, with a link back to the original file --------------------

const PAGE_SIZE = 25;

/** How a document was cut into the passages retrieval searches, with what looks like a bad parse. */
function PassageList({ cut, text, rawUrl }: { cut: DocumentPassages; text: string; rawUrl: string | null }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="passage-list">
      <p className="mono passage-summary">{passageSummary(cut.summary)}</p>
      <ol>
        {cut.passages.map((p) => (
          <li key={p.index}>
            <button type="button" className="passage-row" aria-expanded={open === p.index} onClick={() => setOpen(open === p.index ? null : p.index)}>
              <span className="mono">{passageLabel(p)}</span>
              {p.chars < 200 && <span className="chip">short</span>}
            </button>
            {open === p.index && (
              <>
                <pre className="passage-text">{text.slice(p.char_start, p.char_end)}</pre>
                {rawUrl && p.page_start != null && (
                  <FileLink open url={`${rawUrl}#page=${p.page_start}`} name={`page ${p.page_start}`}>
                    Open page {p.page_start}
                  </FileLink>
                )}
              </>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

/** The names stored with the extraction and theme runs, by company id. */
async function storedCompanyNames(): Promise<Map<string, string>> {
  const lists = (await Promise.all(["theme", "extraction"].map((t) => api.listKnownCompanies(t)))) as { companies: CompanyDirectoryEntry[] }[];
  return new Map(lists.flatMap((l) => l.companies).flatMap((c): [string, string][] => (c.name ? [[c.company_id, c.name]] : [])));
}

function ParsedDocumentsView() {
  const names = useQuery({ queryKey: ["stored-company-names"], queryFn: storedCompanyNames }).data;
  const [rows, setRows] = useState<CachedDocumentRow[]>([]);
  const [total, setTotal] = useState<number | null>(null); // null: not read yet
  const [offset, setOffset] = useState(0);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<CachedDocumentDetail | null>(null);
  const [passages, setPassages] = useState<DocumentPassages | null>(null);
  const [showPassages, setShowPassages] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  async function load() {
    try {
      const res = (await api.listCachedDocuments(offset, PAGE_SIZE)) as { total: number; documents: CachedDocumentRow[] };
      setRows(res.documents);
      setTotal(res.total);
      setError(null);
    } catch (err) {
      setError(err as Error);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offset]);

  async function toggleExpand(row: CachedDocumentRow) {
    if (expandedId === row.id) {
      setExpandedId(null);
      setDetail(null);
      return;
    }
    setExpandedId(row.id);
    setDetail(null);
    setPassages(null);
    setShowPassages(false);
    const [res, cut] = await Promise.all([
      api.getCachedDocumentText(row.id) as Promise<CachedDocumentDetail>,
      api.getCachedDocumentPassages(row.id).catch(() => null),
    ]);
    setDetail(res);
    setPassages(cut);
  }

  return (
    <div>
      <section className="card">
        {error ? <LoadError what="The documents" error={error} onRetry={load} /> : (
          <p className="muted">
            {total === null ? "Parsed documents" : `${total} parsed document${total === 1 ? "" : "s"} cached`}
          </p>
        )}
      </section>

      <section className="card">
        <div className="table-wrap">
          <table className="data-table phone-rows">
            <thead>
              <tr>
                <th>Company</th>
                <th>Doc type</th>
                <th>Title</th>
                <th>Size</th>
                <th>Parser</th>
                <th>Cached at</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <Fragment key={row.id}>
                  <tr className="clickable-row" {...activatable(() => toggleExpand(row))} tabIndex={-1}>
                    <td><RowToggle open={expandedId === row.id} name={row.title ?? `document ${row.id}`} />{row.company_id ? <span title={row.company_id}>{names?.get(row.company_id) ?? companyIdText(row.company_id)}</span> : <span className="muted">unregistered</span>}</td>
                    <td>{row.doc_type ? docTypeLabel(row.doc_type) : "—"}</td>
                    <td>{row.title ?? "—"}</td>
                    <td data-wide>{row.char_len.toLocaleString()} chars</td>
                    <td data-wide title={row.parser_version}>{parserName(row.parser_version)}</td>
                    <td>{when(row.created_at)}</td>
                  </tr>
                  {expandedId === row.id && (
                    <tr>
                      <td colSpan={6} className="detail-cell">
                        {row.company_id && row.doc_type && row.filename ? (
                          <p>
                            <FileLink open url={api.documentRawUrl(row.company_id, row.doc_type, row.filename)} name={row.filename}>
                              view original document
                            </FileLink>
                          </p>
                        ) : (
                          <p className="muted">Source document not separately registered — showing cached text only.</p>
                        )}
                        {passages && (
                          <div className="toolbar">
                            <button className={showPassages ? "nav-tab" : "nav-tab active"} aria-pressed={!showPassages} onClick={() => setShowPassages(false)}>
                              Text
                            </button>
                            <button className={showPassages ? "nav-tab active" : "nav-tab"} aria-pressed={showPassages} onClick={() => setShowPassages(true)}>
                              Passages ({passages.summary.passages})
                            </button>
                          </div>
                        )}
                        {detail === null ? (
                          <p className="muted loading">Loading...</p>
                        ) : showPassages && passages ? (
                          <PassageList
                            cut={passages}
                            text={detail.full_text}
                            rawUrl={row.company_id && row.doc_type && row.filename?.toLowerCase().endsWith(".pdf")
                              ? api.documentRawUrl(row.company_id, row.doc_type, row.filename) : null}
                          />
                        ) : (
                          <pre className="review-json" style={{ maxHeight: 400, overflow: "auto" }}>
                            {detail.full_text}
                          </pre>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        {!error && total === null && <p className="muted loading" role="status">Loading the documents…</p>}
        {!error && total === 0 && <p className="muted">No cached documents yet.</p>}
        <div className="toolbar">
          <button className="secondary" onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} disabled={offset === 0}>
            Prev
          </button>
          <span className="muted">
            {!total ? "" : `${offset + 1}-${Math.min(offset + PAGE_SIZE, total)} of ${total}`}
          </span>
          <button className="secondary" onClick={() => setOffset(offset + PAGE_SIZE)} disabled={!total || offset + PAGE_SIZE >= total}>
            Next
          </button>
        </div>
      </section>
    </div>
  );
}
