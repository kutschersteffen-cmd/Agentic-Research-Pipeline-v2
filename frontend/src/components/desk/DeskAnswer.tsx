import { useCallback, useContext, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/barrier";
import { PANEL_DOCKED, PanelHideContext, useContextSelection, useRowPick, type PanelSelection } from "../../lib/contextPanel";
import { deskRows, exportRows, problem, rowSentences, summary, tableText } from "../../lib/deskRows";
import { downloadRows, type TurnFileFormat } from "../../lib/turnExport";
import { useDeskTurn } from "../../lib/useDeskTurn";
import type { DeskRow, DeskTurn } from "../../types";
import { AnswerTable } from "./AnswerTable";
import { ReportView, type OpenReport } from "./ReportView";
import { RowSource } from "./RowSource";
import { Menu, MenuItem } from "../ui/Menu";
import { Popover } from "../ui/Popover";
import { ToolRow } from "./ToolRow";
import { Icon } from "../Icon";
import { failedLine } from "../../lib/storing";

const FILES: [TurnFileFormat, string][] = [["xlsx", "Excel"], ["pptx", "PowerPoint"], ["pdf", "PDF"]];

/** #/argus/desk/<chatId>: the question's answer table, filling while ARP reads, and the report behind a row. `readsAll` is
 * how many companies it reads when the question named none. */
export function DeskAnswer({ chatId, readsAll }: { chatId: string; readsAll: number | null }) {
  const { chat, turn, stages, error } = useDeskTurn(chatId);
  const [picked, setPicked] = useState<number | null>(null);
  const [report, setReport] = useState<OpenReport | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const rows = useMemo(() => (chat && turn ? deskRows(chat, turn, stages) : []), [chat, turn, stages]);
  const row = picked === null ? undefined : rows[picked];
  const clear = useCallback(() => setPicked(null), []);
  const hidePanel = useContext(PanelHideContext);
  const openReport = useCallback((r: OpenReport) => {
    setReport(r);
    if (!window.matchMedia(PANEL_DOCKED).matches) hidePanel(); // the panel lies over the page and would cover the report
  }, [hidePanel]);
  useContextSelection(useMemo(() => (row && turn ? selectionOf(row, turn, openReport, clear) : null), [row, turn, openReport, clear]));
  const pickRow = useRowPick();

  if (error || !chat || !turn) {
    const text = !error ? (chat && chat.turns.length === 0 ? "No question was asked here yet" : "") : error.message.startsWith("404") ? "This question was not found." : errorDetail(error);
    return <><ToolRow text={text} tone={error ? "act" : undefined} /><section className="desk-body" /></>;
  }
  if (report) {
    return (
      <>
        <ToolRow text={`${report.company}, ${report.filename}`}><button type="button" className="secondary" onClick={() => setReport(null)}><Icon name="Back" />Back to the answer</button></ToolRow>
        <section className="desk-body desk-report" aria-label="Report"><ReportView key={report.url + report.page} report={report} /></section>
      </>
    );
  }
  const running = turn.status === "running";
  const failure = turn.status === "failed" ? problem(turn.error ?? "") : null;
  const limit = rows.map((r) => (r.error ? problem(r.error) : "")).find((t) => t.includes("spending limit"));
  const act = failure ?? limit;
  const reads = running && !rows.length ? "Reading the reports" : readsAll === null || rows.some((r) => r.status !== "reading") ? summary(rows, running) : `No company named, so ARP reads ${readsAll > rows.length ? `${rows.length} of the` : "all"} ${readsAll} companies with a report`;
  const say = async (job: Promise<unknown>, done: string) => { setSaid(await job.then(() => done, (e: Error) => errorDetail(e))); };

  const toExtraction = async () => {
    setSaid("Drafting the first field");
    try {
      const { fields } = await api.draftSchema(turn.question);
      if (!fields.length) throw new Error("no field could be drafted from this question.");
      const flow = await api.flowFromDesk(chat.id, fields.map((f) => ({ field_id: f.field_id, name: f.name, description: f.description, type: f.data_type, unit: f.unit ?? null })));
      window.location.hash = `#/argus/${flow.flow_id}/3`;
    } catch (e) {
      setSaid(failedLine(e, ({ message }) => `The study could not be created: ${problem(message)}`));
    }
  };
  /** The same question to the same companies, once `first` is done. */
  const again = async (first?: () => Promise<unknown>) => {
    try {
      await first?.();
      await api.postDeskTurn(chat.id, turn.question, "quick");
      clear();
      setSaid(null);
      await queryClient.invalidateQueries({ queryKey: ["desk-chat", chatId] });
    } catch (e) {
      setSaid(problem((e as Error).message));
    }
  };
  const upload = async (r: DeskRow, file: File) => {
    setSaid(`Uploading ${file.name}`);
    await again(() => api.uploadDocument(r.company_id!, "annual_report", file));
  };

  return (
    <>
      <ToolRow text={said ?? act ?? reads} tone={act && !said ? "act" : running ? "work" : undefined}>
        {failure || (act && !rows.some((r) => r.status === "answered")) ? !running && <button type="button" className="secondary" onClick={() => void again()}><Icon name="Refresh" />Try again</button> : <>
          <Menu label={<><Icon name="Download" />Export</>} align="right" disabled={running}>
            {FILES.map(([fmt, name]) => <MenuItem key={fmt} onClick={() => void say(downloadRows(turn.question, exportRows(rows, turn), `research-desk-${chat.id}`, fmt), `${name} file saved`)}>{name}</MenuItem>)}
            <MenuItem onClick={() => void say(navigator.clipboard.writeText(tableText(exportRows(rows, turn))), "Table copied")}><Icon name="Copy" />Copy table</MenuItem>
          </Menu>
          <Popover label="Turn into an extraction" align="right" disabled={running}>
            {(close) => <div className="desk-study">
              <p>Opens a new Argus study with {rows.length === 1 ? "this company" : `these ${rows.length} companies`} and this question as its first field. Values are reviewed and saved there.</p>
              <button type="button" onClick={() => { close(); void toExtraction(); }}><Icon name="Add" />Create the study</button>
            </div>}
          </Popover>
        </>}
      </ToolRow>
      <section className="desk-body" tabIndex={0} aria-label="Answers">
        {!failure && <AnswerTable rows={rows} sources={turn.sources} picked={picked} onRetry={() => void again()} onReport={(r, file) => void upload(r, file)}
          onPick={(i) => { setSaid(null); pickRow(i === picked, () => setPicked(i), clear); }} />}
      </section>
    </>
  );
}

/** What the right panel shows for a row; its report opens in the page. */
function selectionOf(row: DeskRow, turn: DeskTurn, open: (r: OpenReport) => void, clear: () => void): PanelSelection {
  const sentences = rowSentences(row, turn);
  const report = reportOf(row, turn, sentences.flatMap((s) => s.citations).find((c) => c.grounded && c.source === row.source)?.quote);
  return {
    title: row.company_name, clearOnEscape: clear, tabs: {},
    panes: [{ id: "answer", label: "Answer and source", content: <RowSource key={row.company_name} sentences={sentences} sources={turn.sources} onOpen={report && (() => open(report))} /> }],
  };
}

/** The report the answer cites, else the first one searched for this company. An attached report has no page of its own. */
function reportOf(row: DeskRow, turn: DeskTurn, quote?: string): OpenReport | undefined {
  const reports = turn.sources.filter((s) => s.kind === "report" && s.company_id === row.company_id);
  const s = reports.find((x) => x.n === row.source) ?? reports[0];
  if (!s?.company_id || !s.doc_type || !s.filename) return undefined;
  const cited = s.n === row.source;
  return { company: row.company_name, filename: s.filename, url: api.documentRawUrl(s.company_id, s.doc_type, s.filename), page: cited ? row.page : null, quote: cited ? quote : undefined };
}
