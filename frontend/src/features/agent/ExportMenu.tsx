import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { scanTurnDisclosure } from "../../lib/disclosureGuard";
import { copyTurnToClipboard, downloadTurnFile, type TurnFileFormat } from "../../lib/turnExport";
import type { AgentTurn } from "../../types";
import { markPressed } from "../../lib/pressedButton";
import { Icon } from "../../components/Icon";
import { apiMessage } from "../../lib/apiError";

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

/** Export of one answer: Excel, PowerPoint, Word, PDF, or the text on the clipboard. The menu lies over the page and moves nothing. */
export function ExportMenu({ turn }: { turn: AgentTurn }) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<{ busy?: boolean; note?: string; error?: string }>({});
  const box = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useId();
  // Under an answer the menu opens upwards, except where the conversation has no room above: there it opens below, and scrolls into view.
  useLayoutEffect(() => {
    const pop = open && box.current?.querySelector<HTMLElement>(".ag-pop");
    if (!pop) return;
    const top = box.current!.closest(".ag-conv")?.getBoundingClientRect().top ?? 0;
    if (pop.getBoundingClientRect().top < top) pop.dataset.below = "";
    pop.scrollIntoView?.({ block: "nearest" });
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  async function run(work: () => Promise<unknown>, note?: string) {
    setOpen(false);
    button.current?.focus();
    markPressed(button.current!); // the choice was made in the menu, which is closed now
    setState({ busy: true });
    try {
      await work();
      setState({ note });
    } catch (e) {
      setState({ error: apiMessage(e) });
    }
  }
  useEffect(() => {
    if (!state.note) return;
    const t = setTimeout(() => setState({}), 2000);
    return () => clearTimeout(t);
  }, [state.note]);
  return (
    <span className="ag-export" ref={box}>
      <button ref={button} type="button" className="secondary ag-btn" aria-expanded={open} aria-controls={menu} disabled={state.busy || scanTurnDisclosure(turn).hasBlock} aria-busy={state.busy}
        onClick={() => { setState({}); setOpen((v) => !v); }}>
        <Icon name="Download" />{state.note ?? "Export"}
      </button>
      {open && (
        <span className="ag-pop" id={menu} role="group" aria-label="Export as">
          {FILES.map(({ fmt, label }) => <button key={fmt} type="button" onClick={() => void run(() => downloadTurnFile(turn, fmt))}>{label}</button>)}
          <button type="button" onClick={() => void run(() => copyTurnToClipboard(turn), "Copied")}><Icon name="Copy" />Copy the text</button>
        </span>
      )}
      <span className="visually-hidden" role="status">{state.note}</span>
      {state.error && <span className="ag-pop error-text" role="alert">{state.error}</span>}
    </span>
  );
}
