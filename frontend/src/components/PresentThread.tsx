// Presentations on the Agent screen (spec presentation-agent, slice 5): a house-deck report made from a brief. Here are its state and the
// settings of a new one; features/agent/PresentView.tsx shows it, and the rules live in lib/present.ts.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { announce } from "../lib/announce";
import { refineChanged, refineErrorText, refineHistory } from "../lib/agent";
import { usePoll } from "../lib/poll";
import { useQueryClient } from "@tanstack/react-query";
import { runListQuery } from "../lib/sharedQueries";
import { attachKind, imageName, presentTurnKind } from "../lib/present";
import type {
  Finding, PresentationIn, PresentationRow, PresentationSources, QuantitativeDataset, RefineTurn, ReportManifest, RunManifest, Storyline,
  TemplateStyleProfile,
} from "../types";
import { apiMessage } from "../lib/apiError";

const RUNNING_MS = 1000; // while a turn runs or the report is gathering or building
const IDLE_MS = 3000;
const notSaved = (reason: string) => `Your last change to the storyline was not saved: ${reason.replace(/\.$/, "")}. Change the line again, then continue.`;
const BUSY_STATUS = new Set(["pending", "planning", "rendering"]);

/** Every Present report, re-read every 3 s, for the threads column. */
export function usePresentations(): { rows: PresentationRow[]; error: string | null; reload: () => Promise<void> } {
  const [rows, setRows] = useState<PresentationRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(() => api.listPresentations().then(
    (r) => { setRows(r); setError(null); },
    (e: Error) => setError(`Present threads could not be loaded: ${apiMessage(e)}.`),
  ), []);
  usePoll(reload, IDLE_MS);
  return { rows, error, reload };
}

type Turn = RefineTurn & { kind: "storyline" | "deck" };

export type Present = ReturnType<typeof usePresent>;

/** One Present thread's state, shared by its stream, composer and stage. `reportId` null keeps it idle. */
export function usePresent(reportId: string | null, onBuilt?: () => void) {
  const [manifest, setManifest] = useState<ReportManifest | null>(null);
  const [storyline, setStoryline] = useState<Storyline | null>(null);
  const [lines, setLines] = useState<Storyline["slides"]>([]); // the storyline's slides as the person sees and edits them
  const [html, setHtml] = useState<string | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [sources, setSources] = useState<PresentationSources | null>(null);
  const [turns, setTurns] = useState<{ storyline: RefineTurn[]; deck: RefineTurn[] } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null); // under the composer
  const [actionError, setActionError] = useState<string | null>(null); // under Approve & Build, Undo, Re-render
  const [posting, setPosting] = useState(false);
  const [working, setWorking] = useState<"approve" | "render" | "undo" | null>(null);
  const [show, setShow] = useState<{ slide: number } | undefined>(undefined);
  const [picked, setPicked] = useState<Finding | null>(null); // the finding last clicked, for **Ask agent to fix**
  const shown = useRef(reportId);
  shown.current = reportId;
  const seen = useRef(""); // what the documents were last read for: refetch them only when this changes
  const savedLines = useRef("[]"); // the lines the API has, or was last sent
  const saved = useRef<Promise<string | null>>(Promise.resolve(null)); // the last save of the storyline, with the reason when it was refused: a build or an instruction waits for it

  const reload = useCallback(async () => {
    if (!reportId) return;
    const asked = reportId;
    try {
      const [m, s, d] = await Promise.all([
        api.getReport(reportId), api.listRefineTurns("storyline", reportId), api.listRefineTurns("deck", reportId),
      ]);
      if (shown.current !== asked) return;
      setManifest(m);
      setTurns({ storyline: s, deck: d });
      const key = [m.status, m.updated_at, m.deck_edited_since_render, ...[...s, ...d].map((t) => `${t.turn_id}:${t.status}`)].join("|");
      if (key !== seen.current) {
        const [sl, h, f, src] = await Promise.all([
          m.status === "storyline_ready" || m.has_deck ? api.getStoryline(reportId).catch(() => null) : null,
          m.has_deck ? api.getDeckHtml(reportId) : null,
          m.has_deck ? api.getReportFindings(reportId).then((r) => r.findings).catch(() => []) : [],
          BUSY_STATUS.has(m.status) && m.status !== "rendering" ? null : api.getPresentationSources(reportId).catch(() => null),
        ]);
        if (shown.current !== asked) return;
        seen.current = key;
        setStoryline(sl);
        setLines(sl?.slides ?? []);
        savedLines.current = JSON.stringify(sl?.slides ?? []);
        setHtml(h);
        setFindings(f);
        setSources(src);
      }
      setLoadError(null);
    } catch (e) {
      if (shown.current === asked) setLoadError(apiMessage(e));
    }
  }, [reportId]);

  // A new thread starts empty and loads at once.
  useEffect(() => {
    setManifest(null);
    setStoryline(null);
    setLines([]);
    setHtml(null);
    setFindings([]);
    setSources(null);
    setTurns(null);
    setLoadError(null);
    setError(null);
    setActionError(null);
    setPosting(false);
    setWorking(null);
    setShow(undefined);
    setPicked(null);
    seen.current = "";
    saved.current = Promise.resolve(null);
    void reload();
  }, [reload]);

  const all: Turn[] = turns
    ? [...turns.storyline.map((t) => ({ ...t, kind: "storyline" as const })), ...turns.deck.map((t) => ({ ...t, kind: "deck" as const }))]
      .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
    : [];
  const running = all.some((t) => t.status === "running");
  const kind = manifest ? presentTurnKind(manifest) : null;
  usePoll(reload, running || (manifest !== null && BUSY_STATUS.has(manifest.status)) ? RUNNING_MS : IDLE_MS, reportId !== null);

  /** Stores the lines as the person changed them, one save after the other; a line without words is not saved. Its answer never
   * writes into the lines: the person may already type in the next one. */
  function saveLines(next: Storyline["slides"]): void {
    const slides = next.filter((s) => s.headline.trim());
    const key = JSON.stringify(slides);
    if (!reportId || !storyline || slides.length === 0 || key === savedLines.current) return;
    const asked = reportId;
    savedLines.current = key;
    saved.current = saved.current.then(async () => {
      try {
        await api.updateStoryline(asked, { ...storyline, slides });
        if (shown.current === asked) setActionError(null);
        return null;
      } catch (e) {
        if (shown.current === asked) {
          setActionError(apiMessage(e));
          savedLines.current = ""; // leaving a line tries again
        }
        return apiMessage(e);
      }
    });
  }

  /** Posts an instruction to the storyline or the deck; null once the API took it (202), else why not. */
  async function send(message: string): Promise<string | null> {
    if (!reportId || !turns || !kind) return "The presentation is still loading.";
    const asked = reportId;
    setPosting(true);
    setError(null);
    const unsaved = await saved.current;
    if (unsaved !== null) {
      const why = notSaved(unsaved);
      if (shown.current === asked) setError(why);
      setPosting(false);
      return why;
    }
    const r = await api.refineWrite(`/api/refine/${kind}/${encodeURIComponent(reportId)}/turns`, { message, history: refineHistory(turns[kind]) });
    const refused = r.status === 202 ? null : refineErrorText(r.status, r.body);
    if (refused === null) await reload();
    else if (shown.current === asked) setError(refused);
    setPosting(false);
    return refused;
  }

  async function run(what: "approve" | "render" | "undo", fn: () => Promise<unknown>) {
    const asked = reportId;
    setWorking(what);
    setActionError(null);
    try {
      await fn();
      await reload();
    } catch (e) {
      if (shown.current === asked) setActionError(apiMessage(e));
    } finally {
      setWorking(null);
    }
  }

  const approve = () => run("approve", async () => {
    if (!reportId) return;
    const unsaved = await saved.current;
    if (unsaved !== null) throw new Error(notSaved(unsaved));
    const m = await api.approveStoryline(reportId);
    onBuilt?.(); // the inbox drops its `Review storyline` row
    if (shown.current !== reportId) return;
    setManifest(m);
    announce("The deck is built.");
  });
  const render = () => run("render", async () => {
    if (!reportId) return;
    const m = await api.renderReport(reportId);
    if (shown.current !== reportId) return;
    setManifest(m);
    announce("PPTX and PDF are re-rendered.");
  });
  const undo = () => run("undo", async () => {
    if (!reportId || !kind) return;
    const r = await api.refineWrite(`/api/refine/${kind}/${encodeURIComponent(reportId)}/undo`);
    if (r.status !== 200) throw new Error(refineErrorText(r.status, r.body));
    announce("Last turn undone.");
  });

  /** A clicked finding: its slide opens, with the button that asks ARP to fix it. */
  const pick = (f: Finding) => {
    setPicked(f);
    setShow({ slide: f.slide + 1 });
  };

  return {
    reportId, manifest, storyline, lines, setLines, saveLines, html, findings, sources, turns: all, kind, running, loadError, error, actionError, working,
    show, picked, pick,
    /** The composer is closed while a turn runs, while one is sent, and while the report has nothing to chat about. */
    busy: posting || running || working !== null || kind === null,
    /** An instruction is on its way or being carried out. */
    changing: posting || running,
    send, approve, render, undo,
    changed: turns ? refineChanged(turns.deck) : [],
  };
}

/** The settings and attachments of a new Present thread; the brief is the composer's text. */
export type PresentDraft = Omit<PresentationIn, "prompt" | "source">;
export const EMPTY_DRAFT: PresentDraft = {};

const PROFILES = ["executive", "client_pitch", "committee", "workshop"] as const;
const PURPOSES = ["recommendation", "review", "process", "briefing"] as const;

/** The controls behind one line in the composer: they open over the page, and Escape or a press outside folds them again. The
 * line counts the attachments, so they are known while it is folded. */
export function PresentOptions(props: { draft: PresentDraft; onChange: (d: PresentDraft) => void; disabled: boolean }) {
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = () => { if (box.current) box.current.open = false; };
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) close(); };
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (box.current?.contains(document.activeElement)) box.current.querySelector("summary")?.focus(); // not lost with the folded field
      close();
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, []);
  const { run_refs, datasets, images } = props.draft;
  const attached = (run_refs?.length ?? 0) + (datasets?.length ?? 0) + (images?.length ?? 0);
  return (
    <details ref={box} className="present-options">
      <summary>Options{attached > 0 && ` (${attached})`}</summary>
      <PresentControls {...props} />
    </details>
  );
}

/** The settings of a new deck in `Present` mode: Profile, Purpose, Theme, Template (only if templates exist) and
 * `+ Attach` (runs, CSV/XLSX, images). */
function PresentControls({ draft, onChange, disabled }: { draft: PresentDraft; onChange: (d: PresentDraft) => void; disabled: boolean }) {
  const [templates, setTemplates] = useState<TemplateStyleProfile[]>([]);
  const [runs, setRuns] = useState<RunManifest[]>([]);
  const [attaching, setAttaching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  useEffect(() => {
    api.listReportTemplates().then((r) => setTemplates(r.templates), () => setTemplates([]));
    queryClient.ensureQueryData(runListQuery).then((rs) => setRuns(rs.filter((r) => r.status === "completed")), () => setRuns([]));
  }, [queryClient]);
  const runRefs = draft.run_refs ?? [];
  const datasets = draft.datasets ?? [];
  const images = draft.images ?? [];

  async function attach(files: FileList | null) {
    if (!files) return;
    setAttaching(true);
    setError(null);
    let next = { ...draft };
    try {
      for (const f of [...files]) {
        const k = attachKind(f.name);
        if (k === "dataset") {
          const d: QuantitativeDataset = await api.uploadReportDataset(f);
          next = { ...next, datasets: [...(next.datasets ?? []), d] };
        } else if (k === "image") {
          const { image_id } = await api.stageReportImage(f);
          next = { ...next, images: [...(next.images ?? []), { image_id, name: imageName(f.name), alt: "" }] };
        } else {
          throw new Error(`${f.name}: attach a CSV, XLSX, PNG or JPEG file.`);
        }
      }
    } catch (e) {
      setError(apiMessage(e));
    } finally {
      onChange(next);
      setAttaching(false);
      if (file.current) file.current.value = "";
    }
  }

  const pick = <K extends keyof PresentDraft>(key: K) => (e: { target: { value: string } }) =>
    onChange({ ...draft, [key]: e.target.value || null });
  return (
    <div className="present-controls">
      <label>Profile
        <select value={draft.profile ?? ""} disabled={disabled} onChange={pick("profile")}>
          <option value="">Default</option>
          {PROFILES.map((v) => <option key={v} value={v}>{v.replace("_", " ")}</option>)}
        </select>
      </label>
      <label>Purpose
        <select value={draft.purpose ?? ""} disabled={disabled} onChange={pick("purpose")}>
          <option value="">Default</option>
          {PURPOSES.map((v) => <option key={v} value={v}>{v}</option>)}
        </select>
      </label>
      <label>Theme
        <select value={draft.theme ?? "light"} disabled={disabled} onChange={pick("theme")}>
          <option value="light">light</option>
          <option value="dark">dark</option>
        </select>
      </label>
      {templates.length > 0 && (
        <label>Template
          <select value={draft.template_id ?? ""} disabled={disabled} onChange={pick("template_id")}>
            <option value="">House</option>
            {templates.map((t) => <option key={t.template_id} value={t.template_id}>{t.source_filename}</option>)}
          </select>
        </label>
      )}
      <details className="present-attach">
        <summary>+ Attach</summary>
        <label>Files (CSV, XLSX, PNG, JPEG)
          <input ref={file} type="file" multiple accept=".csv,.xlsx,.png,.jpg,.jpeg" disabled={disabled || attaching}
            onChange={(e) => void attach(e.target.files)} />
        </label>
        {runs.length > 0 && (
          <label>Run
            <select value="" disabled={disabled} onChange={(e) => e.target.value && !runRefs.some((r) => r.ref_id === e.target.value)
              && onChange({ ...draft, run_refs: [...runRefs, { kind: "run", ref_id: e.target.value }] })}>
              <option value="">Add a completed run…</option>
              {runs.map((r) => <option key={r.run_id} value={r.run_id}>{r.run_type} {r.run_id}</option>)}
            </select>
          </label>
        )}
      </details>
      {(runRefs.length > 0 || datasets.length > 0 || images.length > 0) && (
        <ul className="present-attached" aria-label="Attached">
          {runRefs.map((r) => <li key={`r:${r.ref_id}`}>Run {r.ref_id}</li>)}
          {datasets.map((d) => <li key={`d:${d.dataset_id}`}>{d.name}</li>)}
          {images.map((i) => <li key={`i:${i.image_id}`}>{i.name}</li>)}
          <li><button type="button" className="link-button" disabled={disabled} onClick={() => onChange({ ...draft, run_refs: [], datasets: [], images: [] })}>Clear</button></li>
        </ul>
      )}
      {attaching && <p className="muted loading" role="status">Attaching…</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}
