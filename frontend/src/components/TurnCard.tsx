import { CopyButton } from "./CopyButton";
import { useState, type ReactNode } from "react";
import { scanTurnDisclosure } from "../lib/disclosureGuard";
import { calculationFile, companyTable, copyTurnToClipboard, downloadTurnFile, plainRows, readCalculation, tableColumns } from "../lib/turnExport";
import type { TurnFileFormat } from "../lib/turnExport";
import type { AgentTurn, EarlierRead } from "../types";
import { proposalNote } from "../lib/agent";
import { Icon } from "./Icon";
import { reportOf, type Report } from "../lib/report";
import { ReportFigure, ReportVotes } from "./ReportFigure";
import { apiMessage } from "../lib/apiError";
import { useLiveNames } from "../lib/liveNames";
import { GAP } from "../lib/gap";
import { rasterizeDashboardBlocks, UiBlockRenderer, type OutputProposal, type UiBlock } from "../features/agent/UiBlockRenderer";

type Row = Record<string, unknown>;
const ROWS_SHOWN = 10;
const COLUMNS_SHOWN = 6;
const KPI_LIMIT = 4;

const isRow = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const isRowList = (v: unknown): v is Row[] => Array.isArray(v) && v.every(isRow);
const isScalar = (v: unknown) => v === null || ["string", "number", "boolean"].includes(typeof v);
const cell = (v: unknown) => (!isScalar(v) ? "…" : v === null ? "—" : String(v).replace(/T00:00:00(\+00:00|Z)$/, "")); // a day, not midnight
const prettyKey = (k: string) => k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

function rowsToCsv(columns: string[], rows: Row[]): string {
  const esc = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
  const head = columns.map(esc).join(",");
  const body = rows.map((r) => columns.map((c) => esc(cell(r[c]))).join(","));
  return [head, ...body].join("\n");
}

function downloadCsv(columns: string[], rows: Row[], filename: string) {
  const blob = new Blob([rowsToCsv(columns, rows)], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** Words of an answer; around it, a page can say what stands for the names in them (`LiveNames`). */
function Words({ children }: { children: string }) {
  const show = useLiveNames();
  return <>{show ? show(children) : children}</>;
}

/** Safe inline Markdown for bold (`**…**`) and code (`` `…` ``) without dangerouslySetInnerHTML. */
function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={i}><Words>{part.slice(2, -2)}</Words></strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={i} className="mono">{part.slice(1, -1)}</code>;
    }
    return <Words key={i}>{part}</Words>;
  });
}

const cellsOf = (line: string) => line.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

function MarkdownTable({ rows: [head, ...body] }: { rows: string[][] }) {
  return (
    <div className="table-wrap">
      <table className="data-table stack-on-phone">
        <thead><tr>{head.map((c) => <th key={c} scope="col">{renderInline(c)}</th>)}</tr></thead>
        <tbody>{body.map((r, i) => <tr key={i}>{head.map((h, j) => <td key={h} data-label={h}>{renderInline(r[j] ?? "")}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/** Renders plain text or lightweight Markdown (headings, bullets, numbered lists, tables, paragraphs); `end` follows the last word.
 * A section that has a chart in `report` is drawn; its Markdown table is the same figures. */
export function RichText({ text, end, report }: { text: string; end?: ReactNode; report?: Report | null }) {
  const trimmed = text.trim();
  if (!trimmed.includes("\n") && !/^(#{1,3}\s|[-*]\s|\d+\.\s)/.test(trimmed)) {
    return <p className="ask-answer">{renderInline(trimmed)}{end}</p>;
  }
  const blocks: ReactNode[] = [];
  let bullets: ReactNode[] = [];
  let table: string[][] = [];
  let drawn = false; // inside a section shown as a chart
  const lines = trimmed.split("\n");
  const inline = (part: string, idx: number) => (idx === lines.length - 1 ? <>{renderInline(part)}{end}</> : renderInline(part));
  const flushBullets = (key: string) => {
    if (!bullets.length) return;
    blocks.push(
      <ul key={key} className="ask-md-list">
        {bullets.map((b, i) => <li key={i}>{b}</li>)}
      </ul>,
    );
    bullets = [];
  };
  const flushTable = (key: string) => {
    if (table.length) blocks.push(<MarkdownTable key={key} rows={table} />);
    table = [];
  };
  lines.forEach((raw, idx) => {
    const line = raw.trim();
    if (line.startsWith("|")) {
      flushBullets(`b-${idx}`);
      if (!drawn && !/^\|[\s|:-]+$/.test(line)) table.push(cellsOf(line));
      return;
    }
    flushTable(`t-${idx}`);
    if (!line) {
      flushBullets(`b-${idx}`);
      return;
    }
    const heading = /^#{1,3}\s+(.+)$/.exec(line);
    if (heading) {
      flushBullets(`b-${idx}`);
      const chart = report?.charts.find((c) => c.heading === heading[1]);
      drawn = !!chart;
      if (report && chart) {
        blocks.push(<ReportFigure key={`f-${idx}`} chart={chart} language={report.language} />);
        return;
      }
      blocks.push(<h4 key={`h-${idx}`} className="ask-md-h">{inline(heading[1], idx)}</h4>);
      return;
    }
    const bullet = /^(?:[-*]|\d+\.)\s+(.+)$/.exec(line);
    if (bullet) {
      bullets.push(inline(bullet[1], idx));
      return;
    }
    flushBullets(`b-${idx}`);
    blocks.push(<p key={`p-${idx}`} className="ask-answer">{inline(line, idx)}</p>);
  });
  flushBullets("b-end");
  flushTable("t-end");
  if (end && lines[lines.length - 1].trim().startsWith("|")) blocks.push(<p key="end" className="ask-answer">{end}</p>);
  return <div className="ask-md">{blocks}</div>;
}

function SummaryStrip({ found }: { found: Row }) {
  const src = isRow(found.summary) ? found.summary : isRow(found.portfolio_coverage) ? found.portfolio_coverage : null;
  if (!src) return null;
  const kpis = Object.entries(src).filter(([, v]) => isScalar(v) && v !== null).slice(0, KPI_LIMIT);
  if (kpis.length === 0) return null;
  return (
    <div className="ask-kpis" aria-label="Summary metrics">
      {kpis.map(([k, v]) => (
        <div key={k} className="ask-kpi">
          <span>{prettyKey(k)}</span>
          <strong className="mono">{cell(v)}</strong>
        </div>
      ))}
    </div>
  );
}

const VOTE_TILES: [string, string][] = [
  ["total_items", "Total Items"], ["meetings_count", "Meetings"], ["against_management_count", "Against management"], ["override_count", "Overrides"],
];

/** The tiles of a `query_votes` answer: fixed labels and order (spec ask-voting-answers item 8). */
function VoteTiles({ found }: { found: Row }) {
  const summary = isRow(found.summary) ? found.summary : {};
  return (
    <div className="ask-kpis" aria-label="Summary metrics">
      {VOTE_TILES.map(([key, label]) => (
        <div key={key} className="ask-kpi">
          <span>{label}</span>
          <strong className="mono">{cell(summary[key] ?? 0)}</strong>
        </div>
      ))}
    </div>
  );
}

/** `Scope: <companies> · <from> to <to>[ · <category>][ · votes of <whom>]`: what a `query_votes` answer covered. */
function VoteScope({ found }: { found: Row }) {
  const scope = isRow(found.scope) ? found.scope : {};
  const companies = (Array.isArray(scope.companies) ? scope.companies : []).filter(isRow).map((c) => {
    const issuers = Array.isArray(c.matched_issuers) ? c.matched_issuers.map(String) : [];
    return issuers.length > 0 ? issuers.join(", ") : `${String(c.query)} (no match)`;
  });
  const dates = `${typeof scope.date_from === "string" ? scope.date_from : "all dates"} to ${typeof scope.date_to === "string" ? scope.date_to : "today"}`;
  const category = typeof scope.category === "string" && scope.category ? `${GAP}${scope.category}` : "";
  const by = Array.isArray(found.voted_by) && found.voted_by.length > 0 ? `${GAP}votes of ${found.voted_by.join(" and ")}` : "";
  return <p className="ask-scope muted">{`Scope: ${companies.length > 0 ? companies.join(", ") : "all companies"}${GAP}${dates}${category}${by}`}</p>;
}

function Warnings({ found }: { found: Row }) {
  const listed = (v: unknown) => (Array.isArray(v) ? v : []);
  const warnings = [...listed(isRow(found.provenance) ? found.provenance.warnings : null), ...listed(found.notes)];
  return <>{warnings.map((w, i) => <p key={i} className="ask-warning muted">{String(w)}</p>)}</>;
}

function Narrative({ turn: t }: { turn: AgentTurn }) {
  const text = typeof t.narrative === "string" && t.narrative.trim() ? t.narrative : null;
  if (!text) return null;
  const unverified = t.narrative_unverified ?? [];
  return (
    <>
      <div className="ask-verify-row">
        {unverified.length === 0 ? <span className="ask-pill-ok">Numbers verified</span> : <span className="ask-pill-warn">{`Check figures: ${unverified.join(", ")}`}</span>}
      </div>
      <RichText text={text} report={reportOf(t.result)} />
    </>
  );
}

function ComplianceFootnote({ found }: { found: Row }) {
  const masked = typeof found.masked_l3_count === "number" ? found.masked_l3_count : null;
  const excluded = typeof found.excluded_dialogues_count === "number" ? found.excluded_dialogues_count : null;
  const audience = typeof found.audience === "string" ? found.audience : null;
  if (masked === null && excluded === null && audience !== "external") return null;
  return (
    <div className="ask-footnote">
      {audience === "external" && <span className="ask-pill-ok">External-safe</span>}
      {excluded !== null && <span>{excluded} informational dialogues excluded</span>}
      {masked !== null && <span>{masked} unvalidated L3+ claims withheld</span>}
    </div>
  );
}

/** `calculation` is the id of the calculation that made the rows: until a person accepted it, the CSV says so in its name and in a column. */
function RowTable({ rows: raw, csvName, calculation }: { rows: Row[]; csvName: string; calculation?: string | null }) {
  const rows = plainRows(raw);
  if (rows.length === 0) return <p className="muted">No rows.</p>;
  const columns = tableColumns(rows, COLUMNS_SHOWN);
  async function saveCsv() {
    if (!calculation || (await readCalculation(calculation))?.accepted_at) downloadCsv(columns, rows, csvName);
    else downloadCsv([...columns, "accepted"], rows.map((r) => ({ ...r, accepted: "no" })), `not-accepted-${csvName}`);
  }
  return (
    <>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>
            {rows.slice(0, ROWS_SHOWN).map((r, i) => (
              <tr key={i}>{columns.map((c) => <td key={c}>{cell(r[c])}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="ask-table-foot">
        {rows.length > ROWS_SHOWN ? <p className="muted">{`+${rows.length - ROWS_SHOWN} more`}</p> : <span />}
        <button type="button" className="ask-csv-btn" onClick={() => void saveCsv()}><Icon name="Download" />
          Export CSV
        </button>
      </div>
    </>
  );
}

/** What a typed read returned (spec agent-panel D3): its `answer_text`, else its first list as a table, else its scalars.
 * A model-written `narrative` comes first; a `query_votes` read shows its scope and four fixed tiles (spec ask-voting-answers). */
export function ReadResult({ result, csvName, turn, capability, quiet, written, calculation }: {
  result: unknown; csvName: string; turn?: AgentTurn; capability?: string; quiet?: boolean;
  /** The caller shows the written answer itself, so the read's own `answer_text` is left out. */
  written?: boolean;
  calculation?: string | null;
}) {
  const whole = isRow(result) ? result : {};
  const found = companyTable(whole);
  const votes = (capability ?? turn?.capability) === "query_votes";
  const head = (
    <>
      {votes && <VoteScope found={found} />}
      {turn && !quiet && <Narrative turn={turn} />}
    </>
  );
  const hasNarrative = written || (typeof turn?.narrative === "string" && turn.narrative.trim() !== "");
  const tiles = votes ? <VoteTiles found={found} /> : <SummaryStrip found={found} />;
  if (typeof found.answer_text === "string") {
    return (
      <>
        {head}
        {tiles}
        <Warnings found={whole} />
        {!hasNarrative && <RichText text={found.answer_text} />}
        <ComplianceFootnote found={found} />
      </>
    );
  }
  const key = Object.keys(found).find((k) => isRowList(found[k]));
  if (key === undefined) {
    return (
      <>
        {head}
        {tiles}
        <Warnings found={whole} />
        <dl className="ask-facts">
          {Object.entries(found).filter(([, v]) => isScalar(v)).map(([k, v]) => (
            <div key={k}><dt>{k}</dt><dd className="mono">{cell(v)}</dd></div>
          ))}
        </dl>
        <ComplianceFootnote found={found} />
      </>
    );
  }
  const rows = found[key] as Row[];
  const report = hasNarrative ? reportOf(whole) : null; // its charts stand in the written answer
  return (
    <>
      {head}
      {!report && tiles}
      <Warnings found={whole} />
      {!(votes && rows.length === 0) && (report ? <ReportVotes report={report} rows={rows} total={Number(found.total_matching)} naming={isRow(found.summary) && isRow(found.summary.reason)} /> : <RowTable rows={rows} csvName={csvName} calculation={calculation} />)}
      <ComplianceFootnote found={found} />
    </>
  );
}

function CodeResult({ turn: t, exploration }: { turn: AgentTurn; exploration: ReactNode }) {
  const narrative = typeof t.narrative === "string" && t.narrative.trim() ? t.narrative : null;
  const unverified = t.narrative_unverified ?? [];
  const hasListResult = isRowList(t.result) && t.result.length > 0;
  const hasObjResult = isRow(t.result) && Object.keys(t.result).length > 0;
  const csvName = `${t.skill ?? "exploration"}-${t.turn_id.slice(0, 8)}.csv`;

  if (!narrative) {
    return (
      <div className="ask-code-result">
        <p>Explored with code.</p>
        {hasListResult && <RowTable rows={t.result as Row[]} csvName={csvName} calculation={t.exploration_id} />}
        {exploration}
      </div>
    );
  }
  return (
    <div className="ask-code-result">
      <div className="ask-verify-row">
        {unverified.length === 0 ? (
          <span className="ask-pill-ok">Numbers verified</span>
        ) : (
          <span className="ask-pill-warn">{`Check figures: ${unverified.join(", ")}`}</span>
        )}
      </div>
      <RichText text={narrative} />
      {hasListResult && <RowTable rows={t.result as Row[]} csvName={csvName} calculation={t.exploration_id} />}
      {!hasListResult && hasObjResult && <ReadResult result={t.result} csvName={csvName} calculation={t.exploration_id} />}
      {exploration}
    </div>
  );
}

/** One read under its capability name: an earlier read of a turn, or the data shown while the answer is still written. */
export function ReadSection({ read: r }: { read: EarlierRead }) {
  return (
    <section className="ask-earlier-read" aria-label={r.capability}>
      <h4 className="ask-read-caption">{r.capability}</h4>
      <ReadResult result={r.result} csvName={`${r.capability}.csv`} capability={r.capability} />
    </section>
  );
}

function TurnBody({ turn: t }: { turn: AgentTurn }) {
  const exploration = t.exploration_id ? <a href={`#/agent/exploration/${encodeURIComponent(t.exploration_id)}`}>Open exploration</a> : null;
  if (t.status === "failed" && t.error === "stopped") return <p className="muted">You stopped this answer.</p>;
  if (t.status === "failed") {
    return (
      <>
        <p className="error-text" role="alert">{t.error}</p>
        {t.choice && <a href={`#/agent/chat/${encodeURIComponent(t.thread_id)}`}>Choose in the chat</a>}
        {exploration}
      </>
    );
  }
  if (t.status === "running" && (t.route === "code" || t.route === "plan")) {
    return <p className="ask-working loading" role="status">{t.route === "code" ? "Running analysis…" : "Drafting plan…"}</p>;
  }
  if (t.route === "read") {
    const earlier = t.earlier_reads ?? [];
    // With several reads the written answer comes first, then each read under its capability name.
    return (
      <>
        {earlier.length > 0 && <Narrative turn={t} />}
        {earlier.map((r, i) => (
          <ReadSection key={`${r.capability}-${i}`} read={r} />
        ))}
        {earlier.length > 0 && <h4 className="ask-read-caption">{t.capability}</h4>}
        <ReadResult result={t.result} csvName={`${t.capability ?? "read"}-${t.turn_id.slice(0, 8)}.csv`} turn={t}
          quiet={earlier.length > 0} />
      </>
    );
  }
  if (t.route === "code") return <CodeResult turn={t} exploration={exploration} />;
  if (t.route === "plan") return <><p>A plan was drafted for your approval.</p><a href={`#/agent/${t.plan_id}`}>Review plan</a></>;
  if (t.route === "act") return <><p>{`${t.proposal?.title} for ${t.proposal?.subject}. ${proposalNote(t.proposal)}`}</p><a href={`#/agent/chat/${encodeURIComponent(t.thread_id)}`}>Review the change</a></>;
  if (t.route === "assignment") return <><p>{t.assignment ? `The company analysis of ${t.assignment.company} is written.` : "ARP is writing the company analysis."}</p><a href={`#/agent/chat/${encodeURIComponent(t.thread_id)}`}>Open the analysis</a></>;
  if (t.route === "documents") return <><p>Reading the documents in the Research Desk.</p><a href={`#/argus/desk/${t.desk_chat_id}`}>Open in Research Desk</a></>;
  return null;
}

const FILE_BUTTONS: { fmt: TurnFileFormat; label: string }[] = [
  { fmt: "docx", label: "Word (.docx)" },
  { fmt: "pptx", label: "PowerPoint (.pptx)" },
  { fmt: "xlsx", label: "Excel (.xlsx)" },
  { fmt: "pdf", label: "PDF (.pdf)" },
];

function ShareBar({
  turn,
  selectedFormat = null,
  chartOverrides = {},
}: {
  turn: AgentTurn;
  selectedFormat?: string | null;
  chartOverrides?: Record<string, string>;
}) {
  const [exporting, setExporting] = useState<TurnFileFormat | null>(null);
  const [exportErr, setExportErr] = useState<string | null>(null);

  const hasContent = (typeof turn.narrative === "string" && turn.narrative.trim().length > 0)
    || (isRow(turn.result) && Object.keys(turn.result).length > 0)
    || (isRowList(turn.result) && turn.result.length > 0);
  if (turn.status !== "done" || (turn.route !== "read" && turn.route !== "code") || !hasContent) return null;

  const toShare = async () => (turn.exploration_id ? calculationFile(turn, await readCalculation(turn.exploration_id)) : turn);

  async function onCopy() {
    setExportErr(null);
    try {
      await copyTurnToClipboard(await toShare());
    } catch (e) {
      setExportErr("The browser did not allow the copy. Please try again.");
      throw e;
    }
  }

  async function onFile(fmt: TurnFileFormat) {
    setExportErr(null);
    setExporting(fmt);
    try {
      const uiBlocks = ((turn as AgentTurn & { ui_blocks?: UiBlock[] }).ui_blocks) ?? [];
      const chartImages = await rasterizeDashboardBlocks(uiBlocks, chartOverrides);
      const firstChart = Object.values(chartOverrides)[0] ?? null;
      await downloadTurnFile(await toShare(), fmt, undefined, {
        outputFormat: selectedFormat,
        chartType: firstChart,
        chartImages,
      });
    } catch (e) {
      setExportErr(apiMessage(e));
    } finally {
      setExporting(null);
    }
  }

  const scan = scanTurnDisclosure(turn);
  const blocked = scan.hasBlock;

  return (
    <div className="ask-share-wrap">
      {scan.findings.length > 0 && (
        <div
          className={blocked ? "ask-disclosure-banner ask-disclosure-block" : "ask-disclosure-banner ask-disclosure-warn"}
          role={blocked ? "alert" : "status"}
        >
          <strong>{blocked ? "Export blocked — prohibited disclosure wording:" : "Disclosure wording review:"}</strong>{" "}
          {scan.findings.map((f, i) => (
            <span key={`${f.ruleId}-${i}`}>
              {i > 0 ? GAP : ""}
              <code>{f.matchedText}</code> ({f.category}) — {f.suggestion}
            </span>
          ))}
        </div>
      )}
      <div className="ask-share-bar" role="group" aria-label="Share or export answer">
        <CopyButton icon={false} className="ask-csv-btn" disabled={blocked} copy={onCopy} title={blocked ? "Rewrite blocked disclosure wording before copying" : undefined}>Copy brief</CopyButton>
        {FILE_BUTTONS.map(({ fmt, label }) => (
          <button key={fmt} type="button" className="ask-csv-btn" disabled={exporting !== null || blocked} aria-busy={exporting !== null} onClick={() => void onFile(fmt)} title={blocked ? "Rewrite blocked disclosure wording before exporting" : undefined}>
            {label}
          </button>
        ))}
        <a className="ask-csv-btn ask-share-link" href="#/agent?mode=presentation" title="Build a house slide deck in Presentations">
          Deck
        </a>
        {exportErr && <span className="error-text" role="alert">{exportErr}</span>}
      </div>
    </div>
  );
}

/** One answered turn of the pinned Ask ARP panel: what came back by route, and which route the router took and why. */
export function TurnCard({ turn }: { turn: AgentTurn }) {
  const uiBlocks = ((turn.ui_blocks ?? []) as unknown as UiBlock[]);
  const hasDashChart = uiBlocks.some((b) => b.kind === "dashboard_chart");
  const displayBlocks = uiBlocks.filter((b) => {
    if (hasDashChart && b.block_id === "out-table-0" && b.kind === "data_table") return false;
    if (turn.route === "read" && b.block_id === "out-kpi-grid" && b.kind === "kpi_grid") return false;
    return true;
  });
  const proposal = (turn as AgentTurn & { output_proposal?: OutputProposal | null }).output_proposal ?? null;
  const [selectedFormat, setSelectedFormat] = useState<string | null>(proposal?.selected_format ?? null);
  const [chartOverrides, setChartOverrides] = useState<Record<string, string>>({});

  return (
    <div className="ask-card">
      {turn.skill && <p className="ask-skill-badge" data-skill={turn.skill}>{`Skill: ${turn.skill}`}</p>}
      <TurnBody turn={turn} />
      {(displayBlocks.length > 0 || proposal) && (
        <UiBlockRenderer
          blocks={displayBlocks}
          proposal={proposal}
          selectedFormat={selectedFormat ?? undefined}
          chartOverrides={chartOverrides}
          onSelectFormat={(fmt) => setSelectedFormat(fmt)}
          onChartChange={(id, chartType) => setChartOverrides((prev) => ({ ...prev, [id]: chartType }))}
        />
      )}
      <ShareBar turn={turn} selectedFormat={selectedFormat} chartOverrides={chartOverrides} />
      <details className="help-text">
        <summary>Why this answer</summary>
        <p>{`Route: ${turn.route}`}</p>
        {turn.skill && <p>{`Skill: ${turn.skill}`}</p>}
        {turn.capability && <p>{`Capability: ${turn.capability}`}</p>}
        <p>{`Reason: ${turn.reason}`}</p>
        {turn.standalone_question !== turn.question && <p>{`Read as: ${turn.standalone_question}`}</p>}
      </details>
    </div>
  );
}
