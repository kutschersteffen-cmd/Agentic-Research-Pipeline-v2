import { Suspense, useEffect, useRef, useState } from "react";
import { scanTurnDisclosure } from "../../lib/disclosureGuard";
import { copyTurnToClipboard, downloadTurnFile, type TurnFile, type TurnFileFormat } from "../../lib/turnExport";
import type { AgentTurn } from "../../types";
import { markPressed } from "../../lib/pressedButton";
import { Icon } from "../../components/Icon";
import { Menu, MenuItem } from "../../components/ui/Menu";
import { apiMessage } from "../../lib/apiError";
import { reportOf } from "../../lib/report";
import { AnswerVotesFile, type FileRecord } from "../stewardiq";

const FILES: { fmt: TurnFileFormat; label: string }[] = [
  { fmt: "xlsx", label: "Excel" }, { fmt: "pptx", label: "PowerPoint" }, { fmt: "docx", label: "Word" }, { fmt: "pdf", label: "PDF" },
];

/** What a file of the answer must not say: shown above the answer's buttons, and it stops the export when the wording is prohibited. */
export function DisclosureNote({ turn }: { turn: AgentTurn }) {
  const { findings, hasBlock } = scanTurnDisclosure(turn);
  if (findings.length === 0) return null;
  return (
    <p className="ag-disclosure" role={hasBlock ? "alert" : "status"}>
      <b>{hasBlock ? "Export is blocked. Change this wording first:" : "Check this wording before you share it:"}</b>{" "}
      {findings.map((f) => `“${f.matchedText}” (${f.suggestion})`).join(" ")}
    </p>
  );
}

/** Export of one answer: Excel, PowerPoint, Word, PDF, or the text on the clipboard. */
export function ExportMenu({ turn }: { turn: TurnFile }) {
  const [state, setState] = useState<{ busy?: boolean; note?: string; error?: string }>({});
  /** The format whose voting records are being drawn. */
  const [drawing, setDrawing] = useState<TurnFileFormat | null>(null);
  const box = useRef<HTMLSpanElement>(null);
  const report = [turn.result, ...(turn.earlier_reads ?? []).map((r) => r.result)].map(reportOf).find((r) => r?.companies?.length);

  async function run(work: () => Promise<unknown>, note?: string) {
    markPressed(box.current!.querySelector("button")!); // the choice was made in the menu
    setState({ busy: true });
    try {
      await work();
      setState({ note });
    } catch (e) {
      setState({ error: apiMessage(e) });
    }
  }
  function save(fmt: TurnFileFormat, records?: FileRecord[]) {
    setDrawing(null);
    void run(() => downloadTurnFile(turn, fmt, records));
  }
  const pick = (fmt: TurnFileFormat) => { if (report) { setState({ busy: true }); setDrawing(fmt); } else save(fmt); };
  useEffect(() => {
    if (!state.note) return;
    const t = setTimeout(() => setState({}), 2000);
    return () => clearTimeout(t);
  }, [state.note]);
  return (
    <span className="ag-export" ref={box}>
      <Menu className="secondary ag-btn" label={<><Icon name="Download" />{state.note ?? "Export"}</>} align="right" disabled={scanTurnDisclosure(turn).hasBlock} busy={state.busy}>
        {FILES.map(({ fmt, label }) => <MenuItem key={fmt} onClick={() => pick(fmt)}>{label}</MenuItem>)}
        <MenuItem onClick={() => void run(() => copyTurnToClipboard(turn), "Copied")}><Icon name="Copy" />Copy the text</MenuItem>
      </Menu>
      {report && drawing && (
        <Suspense fallback={null}>
          <AnswerVotesFile companies={report.companies!} language={report.language} format={drawing} onDrawn={(records) => save(drawing, records)} onFailed={(error) => { setDrawing(null); setState({ error }); }} />
        </Suspense>
      )}
      <span className="visually-hidden" role="status">{state.note}</span>
      {state.error && <span className="ag-export-error error-text" role="alert">{state.error}</span>}
    </span>
  );
}
