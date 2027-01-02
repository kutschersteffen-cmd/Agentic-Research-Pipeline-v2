/** Nicely laid-out sharing & export helpers for ARP Agent turns:
 * - Rich HTML + Markdown clipboard copy (pastes cleanly into Outlook, Word, Teams)
 * - Word, PowerPoint, Excel and PDF downloads via POST /api/agent/turns/export/{fmt}
 * - CSV export for tabular results */
import { api, API_BASE, fetchFile, saveBlob } from "../api/client";
import type { AgentTurn, Exploration } from "../types";
import { scanTurnDisclosure } from "./disclosureGuard";

type Row = Record<string, unknown>;
/** `checked`: false where nobody checked the figures of the text against data, so that a file or a copy does not say so. */
export type TurnFile = AgentTurn & { checked?: boolean };

/** The result of a calculation as it may leave ARP: until a person accepted it, its first line says so and nothing calls it checked.
 * `calculation` is null when ARP could not read it; then it counts as not accepted. */
export function calculationFile(turn: AgentTurn, calculation: Exploration | null): TurnFile {
  if (calculation?.accepted_at) return turn;
  const why = calculation?.status === "stopped" ? "A person discarded this result." : "ARP wrote its own code for this result, and nobody has reviewed it.";
  return { ...turn, checked: false, narrative: [`**Not accepted.** ${why}`, turn.narrative].filter(Boolean).join("\n\n") };
}

export const readCalculation = (id: string): Promise<Exploration | null> => api.getExploration(id).catch(() => null);

const FORMAT_RE = /\s*\[Output format:\s*([^\]]+)\]\s*$/;
const MAX_EXPORT_COLS = 8;

const isRow = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const isRowList = (v: unknown): v is Row[] => Array.isArray(v) && v.every(isRow);
const isScalar = (v: unknown) => v === null || ["string", "number", "boolean"].includes(typeof v);
const cellStr = (v: unknown): string =>
  Array.isArray(v) && v.every(isScalar) ? v.map(cellStr).join(", ") || "—" : !isScalar(v) ? "…" : v === null ? "—" : String(v);
const prettyKey = (k: string) => k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
const escHtml = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** A question without the output format the panel attached to it. */
export function cleanQuestion(question: string): { text: string; format: string | null } {
  const m = FORMAT_RE.exec(question);
  return { text: question.replace(FORMAT_RE, "").trim() || question.trim(), format: m ? m[1].trim() : null };
}

function extractKpis(result: unknown): { label: string; value: string }[] {
  if (!isRow(result)) return [];
  const src = isRow(result.summary) ? result.summary : isRow(result.portfolio_coverage) ? result.portfolio_coverage : null;
  if (!src) return [];
  return Object.entries(src)
    .filter(([, v]) => isScalar(v) && v !== null)
    .slice(0, 6)
    .map(([k, v]) => ({ label: prettyKey(k), value: cellStr(v) }));
}

const sectionName = (key: string): string => key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ");

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** Rows as a person reads them: a group of a holdings read is its name and value, and an id column goes when the rows have a name. */
export function plainRows(rows: Row[]): Row[] {
  if (rows.length === 0) return rows;
  if (rows.every((r) => "key" in r && "value" in r && "label" in r)) return rows.map((r) => ({ name: r.label ?? r.key, value: r.value }));
  const keys = Object.keys(rows[0]);
  if (!keys.some((k) => /name|title|label/.test(k))) return rows;
  const named = (k: string) => k.endsWith("_id") && keys.includes(k.replace(/^stored_/, "").replace(/_id$/, "_name"));
  const ids = keys.filter((k) => named(k) || rows.some((r) => typeof r[k] === "string") && rows.every((r) => r[k] == null || (typeof r[k] === "string" && UUID.test(r[k]))));
  return ids.length === 0 ? rows : rows.map((r) => Object.fromEntries(Object.entries(r).filter(([k]) => !ids.includes(k))));
}

/** One row of the filing reads: the passage of an annual report, or a filing and what it reports. */
function filingRow(r: Row): Row {
  const said = typeof r.section === "string" ? { Section: sectionName(r.section), Passage: r.text } : { "What it reports": r.about, Period: r.period ?? null };
  return { Company: r.company_name, Filing: r.form, Filed: r.filed_at, ...said };
}

/** A `query_companies` result as its one table: its groups when it was asked for them, else the company, the figures in the order asked, the end of the fiscal year. Its other
 * list describes the columns. Any other result stays as it is. */
export function companyTable(found: Row): Row {
  const { columns, rows } = found;
  if (isRowList(rows) && rows.length > 0 && rows.every((r) => "company_name" in r && "form" in r && "filed_at" in r)) return { rows: rows.map(filingRow) };
  if (!isRowList(columns) || !isRowList(rows) || columns.length === 0 || !columns.every((c) => typeof c.key === "string")) return found;
  const keys = columns.map((c) => String(c.key));
  const round = (v: unknown) => (typeof v === "number" ? Number(v.toFixed(Math.abs(v) >= 1000 ? 0 : 2)) : v ?? null);
  if (isRowList(found.groups) && found.groups.length > 0) {
    const what = typeof found.sorted_by === "string" ? ` ${found.sorted_by}` : "";
    return { rows: found.groups.map((g) => ({ [found.grouped_by === "country" ? "Country" : "Sector"]: g.key, Companies: g.companies,
      [`Median${what}`]: round(g.median), ...(g.total == null ? {} : { [`Total${what}`]: round(g.total) }) })) };
  }
  return { rows: rows.map((r) => ({ Company: r.company, ...Object.fromEntries(keys.map((k) => [k, round(r[k])])), "Fiscal year to": r.period_end ?? null })) };
}

/** A result with every list of rows as `plainRows` reads it: what a file or the clipboard gets. */
export function plainResult(raw: unknown): unknown {
  const result = isRow(raw) ? companyTable(raw) : raw;
  if (isRowList(result)) return plainRows(result);
  if (!isRow(result)) return result;
  return Object.fromEntries(Object.entries(result).map(([k, v]) => [k, isRowList(v) ? plainRows(v) : v]));
}

const VOTE_COLUMNS = ["meeting_date", "issuer_name", "description", "vote", "management_recommendation", "against_management"];

/** The first `max` columns of a result table. A stored turn comes back from JSONB with its keys reordered, so a vote
 * row (spec ask-voting-answers AC-40) leads with its columns by name: when, who, what, how we voted. */
export function tableColumns(rows: Row[], max: number): string[] {
  const keys = Object.keys(rows[0]).filter((k) => k !== "provenance" && k !== "citations"); // raw JSON, not a column
  const lead = VOTE_COLUMNS.every((c) => c in rows[0]) ? VOTE_COLUMNS : [];
  return [...lead, ...keys.filter((k) => !lead.includes(k))].slice(0, max);
}

function extractTable(raw: unknown): { columns: string[]; rows: Row[] } | null {
  const result = plainResult(raw);
  if (isRowList(result) && result.length > 0) {
    return { columns: tableColumns(result, MAX_EXPORT_COLS), rows: result };
  }
  if (isRow(result)) {
    const key = Object.keys(result).find((k) => isRowList(result[k]) && (result[k] as Row[]).length > 0);
    if (key) {
      const rows = result[key] as Row[];
      return { columns: tableColumns(rows, MAX_EXPORT_COLS), rows };
    }
  }
  return null;
}

type Table = NonNullable<ReturnType<typeof extractTable>>;

function tableMarkdown(table: Table): string[] {
  return [
    `| ${table.columns.map(prettyKey).join(" | ")} |`,
    `| ${table.columns.map(() => "---").join(" | ")} |`,
    ...table.rows.map((r) => `| ${table.columns.map((c) => cellStr(r[c]).replace(/\|/g, "\\|")).join(" | ")} |`),
    "",
  ];
}

function tableHtml(table: Table): string {
  return `<table style="width:100%;border-collapse:collapse;margin:14px 0;font-size:12px;"><thead><tr>${table.columns.map((c) =>
    `<th style="text-align:left;padding:7px 9px;color:#071426;font-weight:600;border-bottom:1px solid #e9e8ea;">${escHtml(prettyKey(c))}</th>`,
  ).join("")}</tr></thead><tbody>${table.rows.map((r) =>
    `<tr>${table.columns.map((c) =>
      `<td style="padding:6px 9px;border-bottom:1px solid #e9e8ea;color:#071426;">${escHtml(cellStr(r[c]))}</td>`,
    ).join("")}</tr>`,
  ).join("")}</tbody></table>`;
}

/** The tables of the earlier reads of a turn, oldest first, each under its capability (spec one-ask-loop). */
function earlierTables(turn: AgentTurn): { capability: string; table: Table }[] {
  return (turn.earlier_reads ?? []).flatMap((r) => {
    const table = extractTable(r.result);
    return table ? [{ capability: r.capability, table }] : [];
  });
}

function inlineMdToHtml(text: string): string {
  return escHtml(text)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code style=\"font-family:Consolas,monospace;background:#f4f4f4;padding:1px 4px;border-radius:3px;\">$1</code>");
}

function markdownBodyToHtml(md: string): string {
  const out: string[] = [];
  let inList = false;
  const closeList = () => { if (inList) { out.push("</ul>"); inList = false; } };
  for (const raw of md.trim().split("\n")) {
    const line = raw.trim();
    if (!line) { closeList(); continue; }
    const h = /^#{1,3}\s+(.+)$/.exec(line);
    if (h) { closeList(); out.push(`<h3 style="margin:14px 0 4px;font-size:13px;color:#071426;">${inlineMdToHtml(h[1])}</h3>`); continue; }
    const b = /^(?:[-*]|\d+\.)\s+(.+)$/.exec(line);
    if (b) { if (!inList) { out.push("<ul style=\"margin:4px 0 8px;padding-left:20px;\">"); inList = true; } out.push(`<li style="margin:2px 0;">${inlineMdToHtml(b[1])}</li>`); continue; }
    closeList();
    out.push(`<p style="margin:6px 0;line-height:1.5;">${inlineMdToHtml(line)}</p>`);
  }
  closeList();
  return out.join("\n");
}

export function buildTurnMarkdown(turn: AgentTurn): string {
  const { text, format } = cleanQuestion(turn.question);
  const lines = [`# ${text}`, ""];
  const meta = [`Date: ${new Date().toISOString().slice(0, 10)}`];
  if (format) meta.push(`Format: ${format}`);
  if (turn.skill) meta.push(`Skill: ${turn.skill}`);
  if (turn.capability) meta.push(`Capability: ${turn.capability}`);
  lines.push(`_${meta.join(" · ")}_`, "");

  const kpis = extractKpis(turn.result);
  if (kpis.length) {
    lines.push("## Key Metrics", ...kpis.map((k) => `- **${k.label}:** ${k.value}`), "");
  }
  const body = (typeof turn.narrative === "string" && turn.narrative.trim())
    || (isRow(turn.result) && typeof turn.result.answer_text === "string" ? turn.result.answer_text.trim() : "");
  if (body) lines.push(body, "");

  const earlier = earlierTables(turn);
  for (const { capability, table } of earlier) lines.push(`## ${prettyKey(capability)}`, ...tableMarkdown(table));
  const table = extractTable(turn.result);
  if (table) {
    if (earlier.length) lines.push(`## ${prettyKey(turn.capability ?? "result")}`);
    lines.push(...tableMarkdown(table));
  }
  if (isRow(turn.result)) {
    const notes: string[] = [];
    if (turn.result.audience === "external") notes.push("External-safe (audience=external)");
    if (typeof turn.result.excluded_dialogues_count === "number") notes.push(`${turn.result.excluded_dialogues_count} informational dialogues excluded`);
    if (typeof turn.result.masked_l3_count === "number") notes.push(`${turn.result.masked_l3_count} unvalidated L3+ claims withheld`);
    if (notes.length) lines.push(`> **Compliance Footnote:** ${notes.join("; ")}.`);
  }
  return lines.join("\n").trim();
}

export function buildTurnHtmlDocument(turn: TurnFile): string {
  const { text, format } = cleanQuestion(turn.question);
  const today = new Date().toISOString().slice(0, 10);
  const kpis = extractKpis(turn.result);
  const table = extractTable(turn.result);
  const body = (typeof turn.narrative === "string" && turn.narrative.trim())
    || (isRow(turn.result) && typeof turn.result.answer_text === "string" ? turn.result.answer_text.trim() : "");
  const unverified = turn.narrative_unverified ?? [];
  const badges: string[] = [];
  if (turn.narrative && turn.checked !== false) badges.push(unverified.length === 0 ? "Numbers Verified" : `${turn.assignment ? "Figures left out" : "Check Figures"}: ${unverified.join(", ")}`);
  if (turn.assignment?.language === "German" && badges.length > 0) badges[0] = unverified.length === 0 ? "Zahlen geprüft" : `Weggelassene Zahlen: ${unverified.map((v) => String(v).replace(".", ",")).join("; ")}`;
  if (isRow(turn.result) && turn.result.audience === "external") badges.push("External-Safe");

  const kpiHtml = kpis.length
    ? `<div style="display:flex;flex-wrap:wrap;gap:10px;margin:14px 0;">${kpis.map((k) =>
      `<div style="flex:1 1 110px;padding:10px 12px;border-top:1px solid #e9e8ea;border-bottom:1px solid #e9e8ea;">`
      + `<div style="font-size:11px;color:#455b6e;">${escHtml(k.label)}</div>`
      + `<div style="font-size:16px;font-weight:600;color:#071426;">${escHtml(k.value)}</div></div>`,
    ).join("")}</div>`
    : "";

  const heading = (capability: string) => `<h3 style="margin:14px 0 4px;font-size:13px;color:#071426;">${escHtml(prettyKey(capability))}</h3>`;
  const earlier = earlierTables(turn);
  const tablesHtml = earlier.map((e) => heading(e.capability) + tableHtml(e.table)).join("")
    + (table ? (earlier.length ? heading(turn.capability ?? "result") : "") + tableHtml(table) : "");

  const notes: string[] = [`Route: ${turn.route}`];
  if (turn.skill) notes.push(`Skill: ${turn.skill}`);
  if (turn.capability) notes.push(`Capability: ${turn.capability}`);
  if (isRow(turn.result) && typeof turn.result.excluded_dialogues_count === "number") {
    notes.push(`${turn.result.excluded_dialogues_count} informational dialogues excluded`);
  }
  if (isRow(turn.result) && typeof turn.result.masked_l3_count === "number") {
    notes.push(`${turn.result.masked_l3_count} unvalidated L3+ claims withheld`);
  }
  const scan = scanTurnDisclosure(turn);
  if (scan.findings.length > 0) {
    notes.push(`Disclosure Review: ${scan.findings.map((f) => `[${f.severity}] '${f.matchedText}'`).join("; ")}`);
  }

  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>${escHtml(text)}</title>`
    + `<style>@page{margin:18mm;}body{font-family:Geist,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#071426;margin:0;padding:24px;max-width:820px;}</style></head><body>`
    + `<div style="font-size:11px;color:#455b6e;margin-bottom:4px;">ARP v2 Research &amp; Stewardship Brief · ${today}${format ? ` · ${escHtml(format)}` : ""}</div>`
    + `<h1 style="margin:0 0 8px;font-size:20px;color:#071426;line-height:1.3;">${escHtml(text)}</h1>`
    + (badges.length ? `<div style="margin-bottom:12px;">${badges.map((b) => `<span style="display:inline-block;margin-right:6px;padding:2px 8px;border:1px solid #e9e8ea;border-radius:999px;font-size:11px;font-weight:600;color:#071426;background:#f4f4f4;">${escHtml(b)}</span>`).join("")}</div>` : "")
    + `<hr style="border:0;border-top:1px solid #e9e8ea;margin:10px 0 14px;" />`
    + kpiHtml
    + (body ? markdownBodyToHtml(body) : "")
    + tablesHtml
    + `<hr style="border:0;border-top:1px solid #e9e8ea;margin:18px 0 8px;" />`
    + `<div style="font-size:11px;color:#455b6e;">${escHtml(notes.join(" · "))}</div>`
    + `</body></html>`;
}

/** A company analysis with its state in the first line, as its files have it: nobody may take a draft for an approved one. */
function withApproval(turn: TurnFile): TurnFile {
  const work = turn.assignment;
  if (!work) return turn;
  const state = work.language === "German"
    ? (work.state === "approved" ? `Freigegeben von ${work.decided_by} am ${work.decided_at?.slice(0, 10)}.` : "Entwurf, nicht freigegeben.")
    : work.state === "approved" ? `Approved by ${work.decided_by} on ${work.decided_at?.slice(0, 10)}.` : "Draft, not approved.";
  return { ...turn, narrative: [state, turn.narrative].filter(Boolean).join("\n\n") };
}

/** Copy rich HTML + Markdown fallback to clipboard so pasting into Outlook, Word, or Teams keeps full layout. */
export async function copyTurnToClipboard(shared: TurnFile): Promise<"rich" | "text"> {
  const turn = withApproval(shared);
  const md = buildTurnMarkdown(turn);
  const html = buildTurnHtmlDocument(turn);
  if (typeof navigator !== "undefined" && navigator.clipboard && typeof ClipboardItem !== "undefined" && typeof navigator.clipboard.write === "function") {
    try {
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": new Blob([html], { type: "text/html" }),
          "text/plain": new Blob([md], { type: "text/plain" }),
        }),
      ]);
      return "rich";
    } catch {
      /* fall through to plain text */
    }
  }
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(md);
  }
  return "text";
}

export interface TurnChartImage {
  title: string;
  chart_type: string;
  png_base64: string;
}

export interface TurnExportOverrides {
  outputFormat?: string | null;
  chartType?: string | null;
  chartImages?: TurnChartImage[];
}

/** Posts the turn to an export route and saves the file under `name` (the server's own file name is not used). */
async function saveTurnFile(
  url: string,
  name: string,
  turn: TurnFile,
  records?: unknown[],
  overrides?: TurnExportOverrides,
): Promise<void> {
  const { blob } = await fetchFile(`${API_BASE}${url}`, {
    question: turn.question,
    route: turn.route,
    skill: turn.skill ?? null,
    capability: turn.capability ?? null,
    reason: turn.reason ?? null,
    narrative: turn.narrative ?? null,
    narrative_unverified: turn.narrative_unverified ?? [],
    checked: turn.checked ?? true,
    // the server makes the tables of an analysis from the reads as they are
    result: (turn.assignment ? turn.result : plainResult(turn.result)) ?? null,
    earlier_reads: (turn.earlier_reads ?? []).map((r) => (turn.assignment ? r : { ...r, result: plainResult(r.result) })),
    ...(records && { records }),
    assignment: turn.assignment ?? null,
    ...(overrides?.outputFormat ? { output_format: overrides.outputFormat } : {}),
    ...(overrides?.chartType ? { chart_type: overrides.chartType } : {}),
    ...(overrides?.chartImages?.length ? { chart_images: overrides.chartImages } : {}),
  });
  saveBlob(blob, name);
}

export type TurnFileFormat = "docx" | "pptx" | "xlsx" | "pdf" | "md" | "html" | "csv" | "json";
const LEGACY_EXPORT_FORMATS = new Set<TurnFileFormat>(["docx", "pptx", "xlsx", "pdf"]);
const exportPathFor = (fmt: TurnFileFormat) =>
  LEGACY_EXPORT_FORMATS.has(fmt) ? `/api/agent/turns/export/${fmt}` : `/api/agent/turns/deliverable/${fmt}`;

/** Download the answer in any supported deliverable format from the backend (spec answer-export + agent-os). */
export const downloadTurnFile = (
  turn: TurnFile,
  fmt: TurnFileFormat,
  records?: unknown[],
  overrides?: TurnExportOverrides,
) =>
  saveTurnFile(
    exportPathFor(fmt),
    `arp-${fmt === "docx" ? "brief" : "answer"}-${turn.turn_id.slice(0, 8)}.${fmt}`,
    turn,
    records,
    overrides,
  );

/** Download any table through the answer export: `question` is its title, each row a record with the same keys. */
export async function downloadRows(question: string, rows: Row[], name: string, fmt: TurnFileFormat): Promise<void> {
  const { blob } = await fetchFile(`${API_BASE}${exportPathFor(fmt)}`, { question, route: "read", result: rows });
  saveBlob(blob, `${name}.${fmt}`);
}

/** Export an entire Agent Board (plan, exploration, or chat) to MD, HTML, JSON, DOCX, XLSX, PPTX, or PDF. */
export async function downloadBoardFile(
  kind: "plan" | "exploration" | "chat",
  threadId: string,
  fmt: Exclude<TurnFileFormat, "csv">,
): Promise<void> {
  const { blob } = await fetchFile(`${API_BASE}/api/agent/boards/${kind}/${encodeURIComponent(threadId)}/export/${fmt}`, {});
  saveBlob(blob, `arp-board-${threadId.slice(0, 8)}.${fmt}`);
}
