import { useEffect, useRef, useState } from "react";
import { api, downloadFile } from "../../api/client";
import type { Present } from "../../components/PresentThread";
import { DeckView } from "../../components/RefineThread";
import { refineResultLines } from "../../lib/agent";
import { reviewSlide } from "../../lib/findings";
import { findingGroups, findingSlide, fixPrompt, tokensLine } from "../../lib/present";
import type { Storyline } from "../../types";
import { dataSourceName, type Source, type Step } from "./answer";
import { Question } from "./ChatView";
import { Fold } from "./PlanRecord";
import { StepList } from "./StepList";
import { WorkButton } from "../../components/WorkButton";
import { Icon } from "../../components/Icon";
import { apiMessage } from "../../lib/apiError";

const slideCount = (n: number): string => (n === 1 ? "1 slide" : `${n} slides`);

/** A presentation in the conversation: the brief, the changes asked for, then the storyline to approve or the slides. */
export function PresentView({ p, canEdit, onFix }: { p: Present; canEdit: boolean; onFix: (text: string) => void }) {
  const { manifest: m, turns, loadError, actionError } = p;
  if (!m) return loadError ? <p className="error-text" role="alert">{loadError}</p> : <p className="ag-lead loading" role="status">Loading the presentation…</p>;
  return (
    <article className="ag-turn">
      <Question text={p.sources?.brief || m.title} />
      {loadError && <p className="error-text" role="alert">{loadError}</p>}
      {turns.map((t) => (
        <div key={`${t.kind}:${t.turn_id}`} className="ag-change">
          <Question text={t.message} />
          {t.status === "running" ? <p className="ag-work" role="status">ARP is changing the {t.kind === "storyline" ? "storyline" : "slides"}.</p>
            : t.status === "failed" ? <p className="error-text">{t.error ?? "The change failed."}</p>
            : t.status === "undone" ? <p className="ag-lead">You undid this change.</p>
            : <p>{t.reply}</p>}
          {t.status !== "running" && t.status !== "undone" && refineResultLines("deck", t).map((line, i) => <p key={i} className="ag-lead">{line}</p>)}
        </div>
      ))}
      {(m.status === "pending" || m.status === "planning") && <p className="ag-work" role="status">ARP is reading the sources and drafting the storyline.</p>}
      {(m.status === "rendering" || p.working === "approve") && <p className="ag-work" role="status">Approved. ARP is building the slides. You can leave this page.</p>}
      {m.status === "failed" && <p className="error-text">{m.error ?? "The presentation could not be made."}</p>}
      {m.status === "storyline_ready" && p.storyline && p.working !== "approve" && <StorylineLines p={p} storyline={p.storyline} canEdit={canEdit} />}
      {m.has_deck && <Slides p={p} canEdit={canEdit} onFix={onFix} />}
      {actionError && <p className="error-text" role="alert">{actionError}</p>}
    </article>
  );
}

/** The storyline as its lines, one per slide. A person changes a line in place; it is saved when they leave it. */
function StorylineLines({ p, storyline, canEdit }: { p: Present; storyline: Storyline; canEdit: boolean }) {
  const { lines, setLines, saveLines: save } = p;
  const list = useRef<HTMLOListElement>(null);
  const remove = (i: number) => {
    const next = lines.filter((_, k) => k !== i);
    setLines(next);
    save(next);
    requestAnimationFrame(() => list.current?.querySelectorAll<HTMLElement>("textarea")[Math.min(i, next.length - 1)]?.focus());
  };
  const add = () => {
    setLines([...lines.filter((l) => l.headline.trim()), { headline: "", purpose: "" } as Storyline["slides"][number]]);
    requestAnimationFrame(() => [...(list.current?.querySelectorAll<HTMLElement>("textarea") ?? [])].at(-1)?.focus());
  };
  /** The line the person is in, with the words it had before. */
  const editing = useRef<{ i: number; before: string } | null>(null);
  /** Leaving a line saves it. An emptied one gets its words back: a slide goes only with Remove. */
  const leave = () => {
    const at = editing.current;
    editing.current = null;
    if (!at) return;
    const next = lines.map((l, k) => (k === at.i && !l.headline.trim() ? { ...l, headline: at.before } : l));
    setLines(next);
    save(next);
  };
  // The browser's Back takes the page away without leaving the line first.
  const latest = useRef(leave);
  latest.current = leave;
  useEffect(() => () => latest.current(), []);
  const closed = p.busy;
  const count = lines.filter((s) => s.headline.trim()).length;
  return (
    <>
      {storyline.answer && <p>{storyline.answer}</p>}
      <ol className="ag-plan ag-lines" aria-label="Storyline" ref={list}>
        {lines.map((s, i) => (
          <li key={i}>
            <span className="mono">{i + 1}</span>
            {canEdit ? (
              <textarea rows={1} aria-label={`Slide ${i + 1}`} value={s.headline} placeholder="What this slide says" disabled={closed}
                onChange={(e) => setLines(lines.map((l, k) => (k === i ? { ...l, headline: e.target.value.replace(/\n/g, " ") } : l)))}
                onFocus={() => { editing.current = { i, before: s.headline }; }} onBlur={leave}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.blur(); } }} />
            ) : <b>{s.headline}</b>}
            {canEdit && <button type="button" className="secondary ag-btn" aria-label={`Remove slide ${i + 1}`} disabled={closed || lines.length === 1} onClick={() => remove(i)}><Icon name="Remove" />Remove</button>}
            {s.purpose && <small>{s.purpose}</small>}
          </li>
        ))}
      </ol>
      {canEdit && (
        <div className="ag-dec" data-box="decision">
          <p><b>Build {count === 1 ? "this slide" : `these ${count} slides`}?</b><br />Click a line to change it.</p>
          {p.turns.some((t) => t.kind === "storyline" && t.status === "done") && <UndoButton p={p} />}
          <button type="button" className="secondary ag-btn" disabled={closed} onClick={add}><Icon name="Add" />Add a slide</button>
          <WorkButton className="ag-btn" disabled={closed || count === 0} onClick={() => p.approve()}><Icon name="Approve" />Approve and build</WorkButton>
        </div>
      )}
    </>
  );
}

const UndoButton = ({ p }: { p: Present }) => (
  <button type="button" className="secondary ag-btn" disabled={p.busy} aria-busy={p.busy} onClick={() => void p.undo()}><Icon name="Undo" />Undo last change</button>
);

/** The slides as they are now, with their files. A slide the automatic check flagged blocks a file until a person accepts it. */
function Slides({ p, canEdit, onFix }: { p: Present; canEdit: boolean; onFix: (text: string) => void }) {
  const [error, setError] = useState<{ file: string; message: string } | null>(null);
  const [notAccepted, setNotAccepted] = useState<Error | null>(null);
  const m = p.manifest!;
  const download = (file: string) => {
    setError(null);
    setNotAccepted(null);
    return downloadFile(api.reportDownloadUrl(m.report_id, file), file).catch((e: Error) => setError({ file, message: e.message }));
  };
  const review = error ? reviewSlide(error.message) : null;
  const remarks = p.findings.filter((f) => f.slide + 1 === review).map((f) => f.message);
  const closed = p.busy;
  return (
    <>
      <div className="ag-deck"><DeckView key={m.report_id} html={p.html} changed={p.changed} show={p.show} /></div>
      {p.picked && canEdit && (
        <div className="ag-dec">
          <p><b>{findingSlide(p.picked)}</b><br />{p.picked.message}</p>
          <button type="button" className="secondary ag-btn" onClick={() => onFix(fixPrompt(p.picked!))}>Ask ARP to fix it</button>
        </div>
      )}
      {m.deck_edited_since_render && (
        <div className="ag-dec" data-box="decision">
          <p><b>The files are older than the slides.</b><br />PowerPoint and PDF do not have the last change yet.</p>
          {canEdit && <WorkButton className="ag-btn" disabled={closed} onClick={() => p.render()}>Update the files</WorkButton>}
        </div>
      )}
      {error && (
        <div className="ag-dec">
          <p role="alert"><b>{review === null ? "The file could not be downloaded." : `Slide ${review} needs your review.`}</b><br />
            {review === null ? apiMessage(error.message) : `${remarks.map((r) => `${r.replace(/\.$/, "")}. `).join("")}Look at the slide, then accept it or ask ARP for a change.`}</p>
          {review !== null && canEdit && (
            <WorkButton className="secondary ag-btn" onClick={() => {
              setNotAccepted(null);
              return api.approveSlide(m.report_id, review).then(() => download(error.file), setNotAccepted);
            }}>Accept slide {review}</WorkButton>
          )}
          {notAccepted && <p className="error-text" role="alert">{apiMessage(notAccepted)}</p>}
        </div>
      )}
      <div className="ag-next">
        <WorkButton className={`ag-btn${m.deck_edited_since_render ? " secondary" : ""}`} onClick={() => download("output.pptx")}><Icon name="Download" />Download PowerPoint</WorkButton>
        <WorkButton className="secondary ag-btn" onClick={() => download("output.pdf")}><Icon name="Download" />Download PDF</WorkButton>
        {canEdit && p.turns.some((t) => t.kind === "deck" && t.status === "done") && <UndoButton p={p} />}
      </div>
    </>
  );
}

const STAGE_TEXT = { data: "Figures", lint: "Wording", fit: "Layout", qa: "Last check" };

/** The steps of a presentation for the Steps pane. */
function presentSteps(p: Present): Step[] {
  const m = p.manifest;
  if (!m) return [];
  const slides = p.lines.length > 0 ? slideCount(p.lines.filter((s) => s.headline.trim()).length) : undefined;
  if (m.status === "pending" || m.status === "planning") return [{ mark: "run", text: "Read the sources and draft the storyline" }, { mark: "idle", text: "Your approval" }, { mark: "idle", text: "Build the slides" }];
  if (m.status === "failed" && !m.has_deck) return [{ mark: "flag", text: "No presentation", detail: "The brief is kept" }];
  const drafted: Step[] = [{ mark: "ok", text: "Read the sources" }, { mark: "ok", text: "Drafted the storyline", detail: slides }];
  if (m.status === "rendering" || p.working === "approve") return [...drafted, { mark: "ok", text: "Storyline approved" }, { mark: "run", text: "Build the slides" }];
  if (!m.has_deck) return [...drafted, { mark: "wait", text: "Your approval", detail: "No slide is built yet" }, { mark: "idle", text: "Build the slides" }];
  return [...drafted, { mark: "ok", text: "Built the slides" },
    p.findings.length === 0 ? { mark: "ok", text: "Checked the slides" } : { mark: "flag", text: "Checked the slides", detail: p.findings.length === 1 ? "1 remark" : `${p.findings.length} remarks` },
    ...(m.deck_edited_since_render ? [{ mark: "wait", text: "Update the files" } as Step] : [])];
}

/** The Steps pane of a presentation: its steps, the remarks of the automatic check, and its record. */
export function PresentRecord({ p, canEdit, onPick }: { p: Present; canEdit: boolean; onPick: () => void }) {
  const m = p.manifest;
  if (!m) return null;
  return (
    <>
      <StepList steps={presentSteps(p)} />
      {p.findings.length > 0 && (
        <Fold title={`Remarks on the slides (${p.findings.length})`}>
          {() => findingGroups(p.findings).map((g) => (
            <section key={g.stage} aria-labelledby={`present-findings-${g.stage}`}>
              <h3 id={`present-findings-${g.stage}`}>{STAGE_TEXT[g.stage]}</h3>
              <ul className="present-findings">
                {g.items.map((f, i) => (
                  <li key={i}><button type="button" className="link-button" onClick={() => { p.pick(f); onPick(); }}>{findingSlide(f)}</button> {f.message}</li>
                ))}
              </ul>
            </section>
          ))}
        </Fold>
      )}
      <Fold title="Record">
        {() => (
          <>
            <p>{tokensLine(m)}</p>
            <p><a href={`#/agent?mode=presentation&id=${encodeURIComponent(m.report_id)}`}>Open in Report Builder</a></p>
            {m.has_deck && canEdit && <button type="button" className="secondary ag-btn" disabled={p.working !== null || p.running} aria-busy={p.working !== null || p.running} onClick={() => void p.render()}>Build the files again</button>}
          </>
        )}
      </Fold>
    </>
  );
}

/** What the presentation was made from, for the Sources pane. */
export function presentSources(p: Present): Source[] {
  const s = p.sources;
  if (!s) return [];
  return [
    ...s.run_refs.map((r) => ({ key: `run:${r}`, title: r, detail: "Run" })),
    ...s.datasets.map((d) => ({ key: `data:${d.dataset_id}`, title: dataSourceName(d.name.replace(/_\d+$/, "")), detail: `Table, ${d.rows} rows` })),
    ...s.images.map((n) => ({ key: `image:${n}`, title: n, detail: "Image" })),
    ...(s.notes.trim() ? [{ key: "notes", title: "What ARP read for the slides", detail: "Notes", text: s.notes }] : []),
  ];
}
