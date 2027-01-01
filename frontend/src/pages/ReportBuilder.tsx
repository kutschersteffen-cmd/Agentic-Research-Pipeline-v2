import { FileImg, FileLink } from "../components/FileLink";
import { useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, downloadFile } from "../api/client";
import { ElapsedLine } from "../components/ElapsedLine";
import { Modal } from "../components/ui/Modal";
import { PanelShowContext, useShowSource, type PanelSelection } from "../lib/contextPanel";
import type {
  AudienceLevel,
  ChartType,
  ContentItem,
  Finding,
  OutputFormat,
  QuantitativeDataset,
  ReportManifest,
  ReportPlan,
  ReportSection,
  SectionLayoutHint,
  Storyline,
  StorylineSlide,
  TemplateStyleProfile,
  Tone,
} from "../types";
import { CHART_TYPES } from "../types";
import { usePresentations } from "../components/PresentThread";
import { longDate, type StepMark } from "../features/agent/answer";
import { Mark } from "../features/agent/StepList";
import { findingText, reviewSlide } from "../lib/findings";
import { draftingLine } from "../lib/progress";
import { WorkButton } from "../components/WorkButton";
import { StatusPill } from "../components/StatusPill";
import { EmptyCard } from "../components/EmptyCard";
import { Icon } from "../components/Icon";
import { useConfirm } from "../lib/useConfirm";
import { LoadError } from "../components/LoadError";
import { apiMessage } from "../lib/apiError";
import { GAP } from "../lib/gap";

const AUDIENCE_LEVELS: AudienceLevel[] = ["executive", "technical", "general"];
const TONES: Tone[] = ["formal", "conversational", "persuasive", "neutral_analytical"];
const OUTPUT_FORMATS: OutputFormat[] = ["pptx", "pdf", "house_deck"];
const FORMAT_LABELS: Partial<Record<OutputFormat, string>> = { house_deck: "House deck (PDF + PPTX)" };
/** How a presentation stands, as the list shows it. */
const STATUS: Record<string, [StepMark, string]> = {
  pending: ["run", "Drafting"], planning: ["run", "Drafting"], plan_ready: ["wait", "Your approval"], storyline_ready: ["wait", "Your approval"],
  rendering: ["run", "Building"], completed: ["ok", "Ready"], failed: ["flag", "Failed"],
};
const LAYOUT_HINTS: SectionLayoutHint[] = ["standard", "chart_focus", "text_only", "section_header"];

function narrativeToText(narrative: ContentItem[]): string {
  return narrative.map((n) => n.text).join("\n");
}

function textToNarrative(text: string): ContentItem[] {
  return text.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => ({ text: line, bullet: true }));
}

/** `items` with entry `index` swapped one step by `delta`, or null when that would leave the list. */
function moved<T>(items: T[], index: number, delta: number): T[] | null {
  const target = index + delta;
  if (target < 0 || target >= items.length) return null;
  const next = [...items];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

/** The lines to show per slide; a finding that is not listed (findingText) is left out, and so is a slide without any. */
function groupBySlide(findings: Finding[]): [number, string[]][] {
  const groups = new Map<number, string[]>();
  for (const f of findings) {
    const text = findingText(f);
    if (text !== null) groups.set(f.slide, [...(groups.get(f.slide) ?? []), text]);
  }
  return [...groups.entries()].sort((a, b) => a[0] - b[0]);
}

/** A deck file's download link; when a slide still needs review, the refusal comes with a button that approves
 * that slide and downloads again. */
function DeckDownload({ reportId, file }: { reportId: string; file: string }) {
  const [error, setError] = useState<Error | null>(null);
  const [notApproved, setNotApproved] = useState<Error | null>(null);
  const [approving, setApproving] = useState(false);
  const url = api.reportDownloadUrl(reportId, file);
  const download = () => {
    setError(null);
    setNotApproved(null);
    return downloadFile(url, file).catch(setError);
  };
  const slide = error && reviewSlide(error.message);
  async function approve(n: number) {
    setApproving(true);
    setNotApproved(null);
    try {
      await api.approveSlide(reportId, n);
      await download();
    } catch (err) {
      setNotApproved(err as Error);
    } finally {
      setApproving(false);
    }
  }
  return (
    <>
      <a href={url} className="button-link" onClick={(e) => { e.preventDefault(); void download(); }}>
        Download {file.split(".").pop()?.toUpperCase()}
      </a>
      {error && (
        <span className="error-text" role="alert">
          {" "}
          {slide === null ? apiMessage(error) : `Slide ${slide} needs review.`}
        </span>
      )}
      {slide !== null && (
        <button type="button" onClick={() => approve(slide)} disabled={approving} aria-busy={approving}>
          Approve slide {slide}
        </button>
      )}
      {notApproved && <span className="error-text" role="alert">{apiMessage(notApproved)}</span>}
    </>
  );
}

/** One report section in the panel's Slide tab: heading, layout, the narrative one point per line, its chart, and its place in the list. */
function SectionEditor({ index, section, last, onPatch, onMove, onRemove }: {
  index: number; section: ReportSection; last: boolean;
  onPatch: (i: number, patch: Partial<ReportSection>) => void; onMove: (i: number, delta: number) => void; onRemove: (i: number) => void;
}) {
  return (
    <div className="slide-editor">
      <div className="inline-fields">
        <input type="text" aria-label={`Section ${index + 1} heading`} value={section.heading} onChange={(e) => onPatch(index, { heading: e.target.value })} placeholder="Section heading" />
        <select aria-label={`Section ${index + 1} layout`} value={section.layout_hint} onChange={(e) => onPatch(index, { layout_hint: e.target.value as SectionLayoutHint })}>
          {LAYOUT_HINTS.map((h) => (
            <option key={h} value={h}>{h}</option>
          ))}
        </select>
      </div>
      {section.layout_hint !== "section_header" && (
        <>
          <label className="field-label">
            Narrative (one point per line)
            <textarea rows={6} value={narrativeToText(section.narrative)} onChange={(e) => onPatch(index, { narrative: textToNarrative(e.target.value) })} />
          </label>
          {section.chart && (
            <div className="inline-fields">
              <span className="chip">Chart on dataset {section.chart.dataset_id}</span>
              <select
                aria-label={`Section ${index + 1} chart type`}
                value={section.chart.chart_type}
                onChange={(e) => onPatch(index, { chart: { ...section.chart!, chart_type: e.target.value as ChartType } })}
              >
                {CHART_TYPES.filter((c) => c !== "table").map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
          )}
          {section.table && <span className="chip">Table on dataset {section.table.dataset_id}</span>}
        </>
      )}
      <div className="toolbar">
        <label className="checkbox-label">
          <input type="checkbox" checked={section.appendix} onChange={(e) => onPatch(index, { appendix: e.target.checked })} /> Appendix
        </label>
        <button className="link-button" onClick={() => onMove(index, -1)} disabled={index === 0}>&uarr; up</button>
        <button className="link-button" onClick={() => onMove(index, 1)} disabled={last}>&darr; down</button>
        <button className="danger" onClick={() => onRemove(index)}><Icon name="Remove" />Remove</button>
      </div>
    </div>
  );
}

/** One house-deck slide in the panel's Slide tab: its headline, subheading (a template has one), purpose and place in the list. */
function SlideEditor({ index, slide, last, approved, templated, onPatch, onMove, onRemove }: {
  index: number; slide: StorylineSlide; last: boolean; approved: boolean; templated: boolean;
  onPatch: (i: number, patch: Partial<StorylineSlide>) => void; onMove: (i: number, delta: number) => void; onRemove: (i: number) => void;
}) {
  return (
    <div className="slide-editor">
      <input type="text" aria-label={`Slide ${index + 1} headline`} value={slide.headline} disabled={approved} onChange={(e) => onPatch(index, { headline: e.target.value })} placeholder={`Slide ${index + 1} headline`} />
      {templated && (
        <input type="text" aria-label={`Slide ${index + 1} subheading`} value={slide.subheading ?? ""} disabled={approved} onChange={(e) => onPatch(index, { subheading: e.target.value })} placeholder="Subheading (one sentence under the headline)" />
      )}
      <input type="text" aria-label={`Slide ${index + 1} purpose`} value={slide.purpose} disabled={approved} onChange={(e) => onPatch(index, { purpose: e.target.value })} placeholder="Purpose (what this slide shows)" />
      {!approved && (
        <div className="toolbar">
          <button className="link-button" onClick={() => onMove(index, -1)} disabled={index === 0}>&uarr; up</button>
          <button className="link-button" onClick={() => onMove(index, 1)} disabled={last}>&darr; down</button>
          <button className="danger" onClick={() => onRemove(index)}><Icon name="Remove" />Remove</button>
        </div>
      )}
    </div>
  );
}

/** The report builder, a mode of Agent ARP (`#/agent?mode=presentation`). `openId` (`&id=<report_id>`, e.g. a Present thread's
 * **Open in Report Builder**) opens that report; `onOpen` moves the address to a report (null: to the builder). The report's sections
 * (a house deck's slides) are a list, and the one picked is edited in the panel's `Slide` tab. `onSelection` takes what the page puts
 * in the panel. */
export function ReportBuilder({ openId, onOpen, onSelection }: {
  openId?: string; onOpen: (id: string | null) => void; onSelection: (selection: PanelSelection | null) => void;
}) {
  // Request inputs
  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState("");
  const [notes, setNotes] = useState("");
  const [datasets, setDatasets] = useState<QuantitativeDataset[]>([]);
  const [template, setTemplate] = useState<TemplateStyleProfile | null>(null);
  const [templates, setTemplates] = useState<TemplateStyleProfile[]>([]);
  const [audienceLevel, setAudienceLevel] = useState<AudienceLevel>("general");
  const [tone, setTone] = useState<Tone>("neutral_analytical");
  const [audienceDescription, setAudienceDescription] = useState("");
  const [focusAreas, setFocusAreas] = useState("");
  const [outputFormat, setOutputFormat] = useState<OutputFormat>("pptx");
  const [deckTheme, setDeckTheme] = useState<"light" | "dark">("light");
  const [targetLength, setTargetLength] = useState<string>("");
  const [maxBullets, setMaxBullets] = useState(6);
  const [includeTitleSlide, setIncludeTitleSlide] = useState(true);
  const [includeAgendaSlide, setIncludeAgendaSlide] = useState(true);
  const [includeAppendix, setIncludeAppendix] = useState(false);
  const [freeInstructions, setFreeInstructions] = useState("");

  // Generation state
  const [busy, setBusy] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const reportsHeading = useRef<HTMLHeadingElement>(null);
  const byHand = useRef<HTMLDetailsElement>(null);
  const openByHand = () => { if (byHand.current) { byHand.current.open = true; byHand.current.scrollIntoView?.({ block: "start" }); } };
  const wanted = useRef(openId); // the report the address names: a late answer for another one, or for a discarded one, is dropped
  const [error, setError] = useState<string | null>(null);
  const [unread, setUnread] = useState<Error | null>(null); // why the list could not be read
  const [formError, setFormError] = useState<string | null>(null); // of the plan made by hand, next to its button
  const [manifest, setManifest] = useState<ReportManifest | null>(null);
  const [plan, setPlan] = useState<ReportPlan | null>(null);
  const [storyline, setStoryline] = useState<Storyline | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [reports, setReports] = useState<ReportManifest[] | null>(null); // null: not read yet

  // Preview state -- a docked thumbnail strip + click-to-enlarge modal for
  // whichever completed report was last opened for preview.
  const [previewReportId, setPreviewReportId] = useState<string | null>(null);
  const [previewTitle, setPreviewTitle] = useState<string>("");
  const [previewPageCount, setPreviewPageCount] = useState(0);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [enlargedPage, setEnlargedPage] = useState<number | null>(null);
  const [picked, setPicked] = useState<number | null>(null); // the section or slide open in the panel's Slide tab
  const showPanel = useContext(PanelShowContext);
  const { rows: threads } = usePresentations();
  const chats = new Set(threads.map((t) => t.report_id)); // these open as a conversation, the others in the builder below

  useEffect(() => {
    refreshReports();
    api.listReportTemplates().then((r) => setTemplates(r.templates)).catch(() => undefined);
  }, []);

  async function refreshReports() {
    try {
      const res = await api.listReports();
      setReports(res.reports);
      setUnread(null);
    } catch (err) {
      setUnread(err as Error);
    }
  }

  async function handleDatasetUpload(file: File) {
    setFormError(null);
    try {
      const ds = await api.uploadReportDataset(file);
      setDatasets((prev) => [...prev, ds]);
    } catch (err) {
      setFormError(apiMessage(err));
    }
  }

  async function handleTemplateUpload(file: File) {
    setFormError(null);
    try {
      const style = await api.uploadReportTemplate(file);
      setTemplate(style);
      setTemplates((prev) => [style, ...prev]);
    } catch (err) {
      setFormError(apiMessage(err));
    }
  }

  async function draftPlan() {
    if (!title.trim() || !notes.trim()) {
      setFormError("Title and qualitative notes are required.");
      return;
    }
    setBusy(true);
    setDrafting(true);
    setFormError(null);
    setPlan(null);
    setStoryline(null);
    setFindings([]);
    try {
      const req = {
        title,
        goal,
        qualitative_notes: notes,
        datasets,
        audience: {
          level: audienceLevel,
          tone,
          description: audienceDescription,
          focus_areas: focusAreas.split(",").map((s) => s.trim()).filter(Boolean),
        },
        layout: {
          output_format: outputFormat,
          theme: deckTheme,
          target_length: targetLength ? Number(targetLength) : null,
          max_bullets_per_slide: maxBullets,
          include_title_slide: includeTitleSlide,
          include_agenda_slide: includeAgendaSlide,
          include_appendix: includeAppendix,
          section_order_hint: [],
          free_instructions: freeInstructions,
        },
        template_id: outputFormat === "house_deck" ? template?.template_id ?? null : null,
      };
      const m = await api.createReport(req, false);
      setManifest(m);
      if (m.output_format === "house_deck") setStoryline(await api.getStoryline(m.report_id));
      else setPlan(await api.getReportPlan(m.report_id));
      refreshReports();
    } catch (err) {
      setFormError(apiMessage(err));
    } finally {
      setBusy(false);
      setDrafting(false);
    }
  }

  const { ask, dialog } = useConfirm();
  const askDiscard = (reportId: string) => ask({ title: "Discard this draft?", text: "The draft and its slides are deleted.", yes: "Discard", no: "Cancel" }, () => void discardReport(reportId));

  const [discarding, setDiscarding] = useState<string | null>(null);
  async function discardReport(reportId: string) {
    setError(null);
    setDiscarding(reportId);
    try {
      await api.deleteReport(reportId);
      reportsHeading.current?.focus(); // the row and its button are about to go: keep the keyboard in this section
      if (manifest?.report_id === reportId) {
        setManifest(null);
        setPlan(null);
        setStoryline(null);
        setFindings([]);
      }
      if (openId === reportId) {
        wanted.current = undefined;
        onOpen(null);
      }
      refreshReports();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setDiscarding(null);
    }
  }

  async function openReport(reportId: string) {
    setError(null);
    setPicked(null);
    try {
      // The plan alone lists the sections, so a manifest that cannot be read does not hide them.
      const m = await api.getReport(reportId).catch(() => null);
      if (wanted.current !== reportId) return;
      setManifest(m);
      const house = m?.output_format === "house_deck";
      const opened = house ? null : await api.getReportPlan(reportId).catch(() => null);
      if (wanted.current !== reportId) return;
      if (m === null && opened === null) throw new Error("The report could not be opened.");
      setPlan(opened);
      const [deck, found] = house
        ? await Promise.all([api.getStoryline(reportId).catch(() => null), api.getReportFindings(reportId)])
        : [null, { findings: [] }];
      if (wanted.current !== reportId) return;
      setStoryline(deck);
      setFindings(found.findings);
    } catch (err) {
      if (wanted.current === reportId) setError(apiMessage(err));
    }
  }

  useEffect(() => {
    wanted.current = openId;
    if (openId) void openReport(openId);
    else {
      setManifest(null);
      setPlan(null);
      setStoryline(null);
      setFindings([]);
      setPicked(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- open the linked report once per address
  }, [openId]);

  async function savePlan() {
    if (!manifest || !plan) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api.updateReportPlan(manifest.report_id, plan);
      setPlan(saved);
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function render() {
    if (!manifest) return;
    setBusy(true);
    setError(null);
    try {
      const m = await api.renderReport(manifest.report_id);
      setManifest(m);
      refreshReports();
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const patchSection = useCallback((index: number, patch: Partial<ReportSection>) => {
    setPlan((p) => p && { ...p, sections: p.sections.map((x, i) => (i === index ? { ...x, ...patch } : x)) });
  }, []);
  const moveSection = useCallback((index: number, delta: number) => {
    setPlan((p) => {
      const sections = p && moved(p.sections, index, delta);
      return p && sections ? { ...p, sections } : p;
    });
    setPicked(index + delta);
  }, []);
  const removeSection = useCallback((index: number) => {
    setPlan((p) => p && { ...p, sections: p.sections.filter((_, i) => i !== index) });
    setPicked(null);
  }, []);

  async function saveStoryline() {
    if (!manifest || !storyline) return;
    setBusy(true);
    setError(null);
    try {
      setStoryline(await api.updateStoryline(manifest.report_id, storyline));
    } catch (err) {
      setError(apiMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function approveAndBuild() {
    if (!manifest || !storyline) return;
    setBusy(true);
    setError(null);
    try {
      if (!storyline.approved) await api.updateStoryline(manifest.report_id, storyline); // build exactly what is on screen
      const m = await api.approveStoryline(manifest.report_id);
      setManifest(m);
      setStoryline({ ...storyline, approved: true });
      setFindings((await api.getReportFindings(m.report_id)).findings);
      refreshReports();
    } catch (err) {
      setError(apiMessage(err));
      api.getReport(manifest.report_id).then(setManifest).catch(() => undefined);
      api.getStoryline(manifest.report_id).then(setStoryline).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  const patchSlide = useCallback((index: number, patch: Partial<StorylineSlide>) => {
    setStoryline((st) => st && { ...st, slides: st.slides.map((x, i) => (i === index ? { ...x, ...patch } : x)) });
  }, []);
  const moveSlide = useCallback((index: number, delta: number) => {
    setStoryline((st) => {
      const slides = st && moved(st.slides, index, delta);
      return st && slides ? { ...st, slides } : st;
    });
    setPicked(index + delta);
  }, []);
  const removeSlide = useCallback((index: number) => {
    setStoryline((st) => st && { ...st, slides: st.slides.filter((_, i) => i !== index) });
    setPicked(null);
  }, []);

  async function openPreview(reportId: string, title: string) {
    showSource();
    setPreviewReportId(reportId);
    setPreviewTitle(title);
    setEnlargedPage(null);
    setPreviewError(null);
    setPreviewLoading(true);
    setPreviewPageCount(0);
    try {
      const res = await api.getReportPreview(reportId);
      setPreviewPageCount(res.page_count);
    } catch (err) {
      setPreviewError(apiMessage(err));
    } finally {
      setPreviewLoading(false);
    }
  }

  const closePreview = useCallback(() => {
    setPreviewReportId(null);
    setPreviewPageCount(0);
    setEnlargedPage(null);
  }, []);

  // The panel: the Slide tab edits the section (or house-deck slide) picked on the page; the preview is its Source tab, the report's
  // page thumbnails under `Preview — <title>`.
  const house = storyline !== null;
  const itemCount = plan ? plan.sections.length : storyline ? storyline.slides.length : 0;
  const slideTitle = picked !== null && picked < itemCount ? `${house ? "Slide" : "Section"} ${picked + 1}` : null;
  const templated = !!manifest?.template_id;
  const approved = storyline?.approved ?? false;
  const slideNode = useMemo<ReactNode>(() => {
    if (picked === null) return null;
    if (plan && picked < plan.sections.length) {
      return <SectionEditor index={picked} section={plan.sections[picked]} last={picked === plan.sections.length - 1} onPatch={patchSection} onMove={moveSection} onRemove={removeSection} />;
    }
    if (storyline && picked < storyline.slides.length) {
      return <SlideEditor index={picked} slide={storyline.slides[picked]} last={picked === storyline.slides.length - 1} approved={approved} templated={templated}
        onPatch={patchSlide} onMove={moveSlide} onRemove={removeSlide} />;
    }
    return null;
  }, [picked, plan, storyline, approved, templated, patchSection, moveSection, removeSection, patchSlide, moveSlide, removeSlide]);
  const selection = useMemo<PanelSelection | null>(() => {
    if (slideNode === null && previewReportId === null) return null;
    const tabs: PanelSelection["tabs"] = {};
    if (slideNode !== null) tabs.slide = slideNode;
    if (previewReportId !== null) {
      tabs.source = (
        <div className="preview-source">
          {previewLoading && <p className="muted loading">Rendering preview...</p>}
          {previewError && <p className="error-text" role="alert">{previewError}</p>}
          {!previewLoading && !previewError && previewPageCount === 0 && <p className="muted">No pages to show.</p>}
          {!previewLoading && !previewError && previewPageCount > 0 && (
            <div className="preview-thumb-grid">
              {Array.from({ length: previewPageCount }, (_, i) => i + 1).map((p) => (
                <button key={p} className="preview-thumb" onClick={() => setEnlargedPage(p)}>
                  <FileImg url={api.reportPreviewPageUrl(previewReportId, p)} alt={`Page ${p}`} />
                  <span>{p}</span>
                </button>
              ))}
            </div>
          )}
          <button type="button" className="link-button source-panel-close" onClick={closePreview}>Close source</button>
        </div>
      );
    }
    return {
      title: slideNode !== null ? (slideTitle ?? "Slide") : `Preview — ${previewTitle}`,
      clearOnEscape: () => { closePreview(); setPicked(null); },
      tabs,
    };
  }, [slideNode, slideTitle, previewReportId, previewTitle, previewLoading, previewError, previewPageCount, closePreview]);
  const publish = onSelection;
  useLayoutEffect(() => {
    publish(selection);
    return () => publish(null);
  }, [publish, selection]);
  const showSource = useShowSource();
  const pick = (i: number) => {
    setPicked(i);
    showPanel("slide");
  };

  const listedFindings = groupBySlide(findings);

  return (
    <>
      {dialog}
      <h2 ref={reportsHeading} tabIndex={-1} className="visually-hidden">All presentations</h2>
      {unread ? <LoadError what="The presentations" error={unread} onRetry={refreshReports} />
        : !reports ? <p className="ag-lead loading" role="status">Loading the presentations…</p>
        : reports.length === 0 ? (
          <EmptyCard title="No presentations yet" text="Describe it below. ARP writes the storyline first, you approve it, then the slides are made.">
            <button type="button" className="secondary" onClick={openByHand}><Icon name="Edit" />Build the plan by hand</button>
          </EmptyCard>
        ) : <p className="ag-lead">Start a new one in the box below, or open one of these.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {reports && reports.length > 0 && (
        <div className={openId ? "ag-rows ag-picker" : "ag-rows"} tabIndex={0} role="region" aria-label="All presentations">
          <table aria-label="Presentations">
            <thead><tr><th>Title</th><th className="ag-wide">Created</th><th>Status</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>
              {reports.map((r) => {
                const [mark, text] = STATUS[r.status] ?? ["idle", r.status];
                const title = r.title || "Untitled";
                return (
                  <tr key={r.report_id} aria-current={r.report_id === openId ? "true" : undefined}>
                    <td>{chats.has(r.report_id) ? <a href={`#/agent/presentation/${encodeURIComponent(r.report_id)}`}>{title}</a> : <button type="button" onClick={() => onOpen(r.report_id)}>{title}</button>}</td>
                    <td className="ag-wide ag-date">{longDate(r.created_at)}</td>
                    <td><span className="ag-status"><Mark mark={mark} />{text}</span></td>
                    <td className="ag-num">
                      {/* a failed row that still has an output was finished once (its re-render failed): not a draft */}
                      {(r.status === "plan_ready" || r.status === "storyline_ready" || (r.status === "failed" && !r.output_filename)) && (
                        <button type="button" disabled={discarding !== null} aria-busy={discarding === r.report_id} onClick={() => askDiscard(r.report_id)}>Discard</button>
                      )}
                      {r.status === "completed" && (
                        <>
                          <WorkButton className="ag-wide" onClick={() => openPreview(r.report_id, r.title)}>Preview</WorkButton>{" "}
                          <FileLink url={api.reportDownloadUrl(r.report_id)} name={r.report_id}>Download</FileLink>
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    <div className="page scr-page scr-flat">
    <div className="page-body">

      <details className="plan-by-hand" ref={byHand} data-empty={reports?.length === 0 || undefined}>
      <summary>Build the plan by hand</summary>
      <section className="card">
        <h2>1. Content</h2>
        <label className="field-label">
          Title
          <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Electrification Thematic Review" />
        </label>
        <label className="field-label">
          Qualitative notes / findings
          <textarea rows={6} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Paste analysis, findings, talking points..." />
        </label>

        <label className="field-label">
          Quantitative datasets (CSV/XLSX)
          <input type="file" accept=".csv,.xlsx,.xlsm" onChange={(e) => e.target.files?.[0] && handleDatasetUpload(e.target.files[0])} />
        </label>
        {datasets.length > 0 && (
          <div className="chip-row">
            {datasets.map((ds, i) => (
              <span className="chip" key={ds.dataset_id}>
                {ds.name} ({ds.rows.length} rows)
                <button className="link-button" style={{ marginLeft: 6 }} onClick={() => setDatasets(datasets.filter((_, j) => j !== i))}>
                  &times;
                </button>
              </span>
            ))}
          </div>
        )}

        {outputFormat !== "house_deck" ? (
          <p className="muted">A template applies to the House deck format only; the other formats come out in the house style.</p>
        ) : (
          <>
            <label className="field-label">
              Template (optional — ingest a .pptx to match its house style)
              <input type="file" accept=".pptx" onChange={(e) => e.target.files?.[0] && handleTemplateUpload(e.target.files[0])} />
            </label>
            {templates.length > 0 && (
              <select aria-label="Template" value={template?.template_id ?? ""} onChange={(e) => setTemplate(templates.find((t) => t.template_id === e.target.value) ?? null)}>
                <option value="">(no template)</option>
                {templates.map((t) => (
                  <option key={t.template_id} value={t.template_id}>
                    {t.source_filename} ({t.layouts.length} layouts)
                  </option>
                ))}
              </select>
            )}
            {template && (
              <p className="muted">
                Using "{template.source_filename}" — {template.layouts.length} layout(s), fonts {template.major_font ?? "?"}/{template.minor_font ?? "?"}.
              </p>
            )}
          </>
        )}
      </section>

      <section className="card">
        <h2>2. Audience &amp; layout</h2>
        <div className="inline-fields">
          <div>
            <label className="field-label">
              Audience level
              <select value={audienceLevel} onChange={(e) => setAudienceLevel(e.target.value as AudienceLevel)}>
                {AUDIENCE_LEVELS.map((l) => (
                  <option key={l} value={l}>{l}</option>
                ))}
              </select>
            </label>
          </div>
          <div>
            <label className="field-label">
              Tone
              <select value={tone} onChange={(e) => setTone(e.target.value as Tone)}>
                {TONES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </label>
          </div>
          <div>
            <label className="field-label">
              Output format
              <select value={outputFormat} onChange={(e) => setOutputFormat(e.target.value as OutputFormat)}>
                {OUTPUT_FORMATS.map((f) => (
                  <option key={f} value={f}>{FORMAT_LABELS[f] ?? f}</option>
                ))}
              </select>
            </label>
          </div>
          {outputFormat === "house_deck" && (
            <div>
              <span className="field-label">Deck colours</span>
              <div className="theme-switch" role="group" aria-label="Deck colour theme" style={{ margin: 0, width: 160 }}>
                {(["light", "dark"] as const).map((m) => (
                  <button key={m} type="button" className={deckTheme === m ? "on" : undefined} aria-pressed={deckTheme === m} onClick={() => setDeckTheme(m)}>
                    {m === "light" ? "Light" : "Dark"}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
        {outputFormat === "house_deck" && (
          <label className="field-label">
            Goal — what should the audience decide or believe?
            <input type="text" value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Approve the utilities underweight" />
          </label>
        )}
        <label className="field-label">
          Audience description
          <input type="text" value={audienceDescription} onChange={(e) => setAudienceDescription(e.target.value)} placeholder="Investment committee, 20 minutes, wants the recommendation up front" />
        </label>
        <label className="field-label">
          Focus areas (comma-separated)
          <input type="text" value={focusAreas} onChange={(e) => setFocusAreas(e.target.value)} placeholder="risk, valuation, ESG" />
        </label>

        <div className="inline-fields">
          <div>
            <label className="field-label">
              Target length (slides/sections)
              <input type="number" value={targetLength} onChange={(e) => setTargetLength(e.target.value)} placeholder="planner's choice" />
            </label>
          </div>
          <div>
            <label className="field-label">
              Max bullets per slide
              <input type="number" value={maxBullets} onChange={(e) => setMaxBullets(Number(e.target.value))} />
            </label>
          </div>
        </div>
        <label className="checkbox-label">
          <input type="checkbox" checked={includeTitleSlide} onChange={(e) => setIncludeTitleSlide(e.target.checked)} /> Include title slide
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={includeAgendaSlide} onChange={(e) => setIncludeAgendaSlide(e.target.checked)} /> Include agenda slide (pptx)
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={includeAppendix} onChange={(e) => setIncludeAppendix(e.target.checked)} /> Route detailed material to an appendix
        </label>
        <label className="field-label">
          Other layout/style instructions
          <textarea rows={2} value={freeInstructions} onChange={(e) => setFreeInstructions(e.target.value)} placeholder="lead with the risk section, one chart per slide max..." />
        </label>

        <button onClick={draftPlan} disabled={busy} aria-busy={busy}>
          {outputFormat === "house_deck" ? "Draft storyline" : "Draft content plan"}
        </button>
        {drafting && <ElapsedLine text={(seconds) => draftingLine(outputFormat, seconds)} />}
        {formError && <p className="error-text" role="alert">{formError}</p>}
      </section>
      </details>

      {plan && (
        <section className="card">
          <div className="section-heading">
            <h2>3. Review &amp; render</h2>
            {manifest && <StatusPill status={manifest.status} />}
          </div>

          <label className="field-label">
            Deck/report title
            <input type="text" value={plan.title} onChange={(e) => setPlan({ ...plan, title: e.target.value })} />
          </label>
          <label className="field-label">
            Subtitle
            <input type="text" value={plan.subtitle} onChange={(e) => setPlan({ ...plan, subtitle: e.target.value })} />
          </label>

          <ol className="slide-items" aria-label="Sections">
            {plan.sections.map((section, i) => (
              <li key={i}>
                <button type="button" aria-pressed={picked === i} onClick={() => pick(i)}>
                  <span className="mono">{i + 1}</span>
                  <span>{section.heading || "(no heading)"}</span>
                  <span className="muted">{section.layout_hint}{section.appendix ? `${GAP}appendix` : ""}</span>
                </button>
              </li>
            ))}
          </ol>

          {manifest && (
            <div className="toolbar">
              <button onClick={savePlan} disabled={busy} aria-busy={busy}><Icon name="Save" />Save plan changes</button>
              <button onClick={render} disabled={busy} aria-busy={busy}>Render {manifest.output_format}</button>
              {manifest.status === "completed" && (
                <>
                  <button className="link-button" onClick={() => openPreview(manifest.report_id, plan.title || manifest.title)}>
                    Preview
                  </button>
                  <FileLink url={api.reportDownloadUrl(manifest.report_id)} name={`${manifest.report_id}.${manifest.output_format}`}>
                    Download {manifest.output_format}
                  </FileLink>
                </>
              )}
            </div>
          )}
          {manifest?.error && <p className="error-text" role="alert">{manifest.error}</p>}
        </section>
      )}

      {manifest && storyline && (
        <section className="card">
          <div className="section-heading">
            <h2>3. Storyline</h2>
            <StatusPill status={manifest.status} />
          </div>
          <p className="help-text">One takeaway headline per slide. Read top to bottom, they should tell the whole argument.</p>

          <label className="field-label">
            Deck title
            <input type="text" value={storyline.title} disabled={storyline.approved} onChange={(e) => setStoryline({ ...storyline, title: e.target.value })} />
          </label>
          <label className="field-label">
            Subtitle
            <input type="text" value={storyline.subtitle} disabled={storyline.approved} onChange={(e) => setStoryline({ ...storyline, subtitle: e.target.value })} />
          </label>

          <ol className="slide-items" aria-label="Slides">
            {storyline.slides.map((slide, i) => (
              <li key={i}>
                <button type="button" aria-pressed={picked === i} onClick={() => pick(i)}>
                  <span className="mono">{i + 1}</span>
                  <span>{slide.headline || "(no headline)"}</span>
                  <span className="muted">{slide.purpose}</span>
                </button>
              </li>
            ))}
          </ol>

          <div className="toolbar">
            {!storyline.approved && (
              <>
                <button className="link-button" onClick={() => setStoryline({ ...storyline, slides: [...storyline.slides, { headline: "", subheading: "", purpose: "", source_refs: [], visual: null, chart_kind: null, rationale: "", section: null, kicker: "" }] })}>
                  + Add headline
                </button>
                <button onClick={saveStoryline} disabled={busy} aria-busy={busy}><Icon name="Save" />Save</button>
                <button
                  onClick={approveAndBuild}
                  disabled={busy || storyline.slides.length === 0 || storyline.slides.some((s) => !s.headline.trim())} aria-busy={busy}
                  title={storyline.slides.some((s) => !s.headline.trim()) ? "Every slide needs a headline" : undefined}
                ><Icon name="Approve" />
                  Approve & build
                </button>
              </>
            )}
            {storyline.approved && manifest.status === "failed" && (
              <button onClick={approveAndBuild} disabled={busy} aria-busy={busy}><Icon name="Refresh" />Retry build</button>
            )}
            {manifest.has_deck && <a href={`#/agent/refine/deck/${encodeURIComponent(manifest.report_id)}`} className="button-link">Refine in Agent</a>}
            {manifest.status === "completed" && (
              <>
                <button className="link-button" onClick={() => openPreview(manifest.report_id, storyline.title || manifest.title)}>
                  Preview
                </button>
                {manifest.output_files.map((f) => (
                  <DeckDownload key={f} reportId={manifest.report_id} file={f} />
                ))}
              </>
            )}
          </div>
          {manifest.error && <p className="error-text" role="alert">{manifest.error}</p>}

          {listedFindings.length > 0 && (
            <>
              <h3>Findings</h3>
              {listedFindings.map(([slide, items]) => (
                <div className="review-item" key={slide}>
                  <strong>{slide === 0 ? "Title slide" : `Slide ${slide}`}</strong>
                  <ul>
                    {items.map((text, j) => (
                      <li key={j}>{text}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </>
          )}
        </section>
      )}
    </div>

    {enlargedPage && previewReportId && (
      <Modal title={`${previewTitle} — page ${enlargedPage} / ${previewPageCount}`} onClose={() => setEnlargedPage(null)}>
        <FileImg className="modal-image" url={api.reportPreviewPageUrl(previewReportId, enlargedPage)} alt={`Page ${enlargedPage}`} />
        <div className="toolbar">
          <button onClick={() => setEnlargedPage((p) => Math.max(1, (p ?? 1) - 1))} disabled={enlargedPage <= 1}>
            &larr; Prev
          </button>
          <button onClick={() => setEnlargedPage((p) => Math.min(previewPageCount, (p ?? 1) + 1))} disabled={enlargedPage >= previewPageCount}>
            Next &rarr;
          </button>
        </div>
      </Modal>
    )}
    </div>
    </>
  );
}
