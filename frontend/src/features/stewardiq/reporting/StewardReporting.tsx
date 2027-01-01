import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import type { components } from "../../../api/schema.gen";
import { useContextSelection, useRowPick, type PanelSelection } from "../../../lib/contextPanel";
import { useMe } from "../../../lib/reviewer";
import { RANK, canRatify, e8Label, heldBackCount, ledgerGate, ledgerLevel, ledgerPart } from "./reporting";
import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { apiMessage } from "../../../lib/apiError";
import { storing } from "../../../lib/storing";
import { GAP } from "../../../lib/gap";

type Audience = "external" | "internal_audit";
type Framework = "fir_voice" | "uksc" | "srd2" | "sfdr";
type Toggles = components["schemas"]["LayerBToggles"];
type Flag = { phrase: string; suggestion?: string; category?: string };

const FRAMEWORKS: { id: Framework; label: string }[] = [
  { id: "fir_voice", label: "FIR VOICE outcome brief" },
  { id: "uksc", label: "UK Stewardship Code" },
  { id: "srd2", label: "SRD II disclosure" },
  { id: "sfdr", label: "SFDR PAI brief" },
];
const frameworkLabel = (id: string | null): string => !id ? "" : FRAMEWORKS.find((f) => f.id === id)?.label ?? id;
const TOGGLE_LABELS: [keyof Toggles, string][] = [
  ["engagement", "Engagement objectives"],
  ["voting", "Proxy voting"],
  ["evidence_triad", "Evidence triad"],
  ["anonymise", "Anonymise issuers"],
];
function download(path: string, name: string, setError: (e: string | null) => void) {
  setError(null);
  downloadFile(api.stewardshipReportingUrl(path), name).catch((e: Error) => setError(apiMessage(e)));
}

/** `Engagement ledger`: the FIR VOICE lines of the engagements, for clients or for the internal audit. */
export function LayerA() {
  const role = useMe()?.role ?? "viewer";
  const [audience, setAudience] = useState<Audience>("external");
  const [error, setError] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["stewardiq", "layer-a", audience],
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/reporting/layer-a", { params: { query: { audience } } })),
  });
  const d = q.data;
  const heldBack = d ? heldBackCount(d.rows) : 0;
  const [pickedLine, setPickedLine] = useState<string | null>(null);
  const pick = useRowPick();
  const lineKey = (row: Record<string, string | number | null>) => `${row.case_id}:${row.objective_id}`;
  const line = (d?.rows as Record<string, string | number | null>[] | undefined)?.find((r) => lineKey(r) === pickedLine) ?? null;
  const selection = useMemo<PanelSelection | null>(() => {
    if (!line) return null;
    return {
      title: `${line.issuer_name}`,
      detail: `${line.objective_description ?? line.objective_id}`,
      panes: [{
        id: "derivation",
        label: "Derivation",
        content: (
          <dl className="rep-line">
            <div><dt>Influence level</dt><dd>{ledgerLevel(line)}</dd></div>
            <div><dt>Our part</dt><dd>{ledgerPart(line)}</dd></div>
            <div><dt>May it be reported?</dt><dd>{ledgerGate(line).text}</dd></div>
            <div><dt>How it was worked out</dt><dd>{line.voice_derivation_formula}</dd></div>
          </dl>
        ),
      }],
      tabs: {},
      clearOnEscape: () => setPickedLine(null),
    };
  }, [line]);
  useContextSelection(selection);
  return (
    <section aria-label="Layer A ledger">
      <div className="toolbar">
        <div className="seg" role="group" aria-label="Audience">
          <button aria-pressed={audience === "external"} onClick={() => setAudience("external")}>
            For clients
          </button>
          {RANK[role] >= 1 && (
            <button aria-pressed={audience === "internal_audit"} onClick={() => setAudience("internal_audit")}>
              Internal audit
            </button>
          )}
        </div>
        {d && (
          <span className="muted" role="status">
            {d.row_count} rows, {d.column_count} columns in the file{heldBack > 0 && `${GAP}${heldBack} held back`}{d.excluded_dialogues_count > 0 && `${GAP}${d.excluded_dialogues_count} ${d.excluded_dialogues_count === 1 ? "dialogue" : "dialogues"} left out`}
          </span>
        )}
        <button className="secondary rep-csv" onClick={() => download(`/layer-a.csv?audience=${audience}`, `voice_layer_a_${audience}.csv`, setError)}><Icon name="Download" />
          CSV
        </button>
        <button className="secondary" onClick={() => download(`/layer-a.pdf?audience=${audience}`, `voice_layer_a_${audience}.pdf`, setError)}><Icon name="Download" />
          PDF
        </button>
      </div>
      {d && <p className="muted">A level goes into the file once its goal is closed, as on VOICE influence.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
      {q.isError && <LoadError what="The ledger" error={q.error} />}
      {q.isPending && <p className="muted loading" role="status">Loading…</p>}
      {d && d.rows.length === 0 && (
        <p className="muted">No engagements in the ledger yet. <a href="#/engagements/new">Start an engagement</a></p>
      )}
      {d && d.rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table phone-rows ledger-table">
            <thead>
              <tr>
                <th>Company</th>
                <th>Goal</th>
                <th>Influence level</th>
                <th>Our part</th>
                <th>May it be reported?</th>
              </tr>
            </thead>
            <tbody>
              {d.rows.map((r) => {
                const row = r as Record<string, string | number | null>;
                const gate = ledgerGate(row);
                return (
                  <tr key={lineKey(row)} data-row aria-selected={pickedLine === lineKey(row)} onClick={() => pick(pickedLine === lineKey(row), () => setPickedLine(lineKey(row)), () => setPickedLine(null))}>
                    <td data-name><button type="button" className="row-pick" aria-expanded={pickedLine === lineKey(row)}>{row.issuer_name}</button></td>
                    <td data-label="Goal">{row.objective_description ?? row.objective_id}</td>
                    <td data-label="Influence level">{ledgerLevel(row)}</td>
                    <td data-label="Our part">{ledgerPart(row)}</td>
                    <td data-label="May it be reported?"><span className={`ledger-gate ledger-${gate.kind}`}><Icon name={gate.kind === "yes" ? "Done" : gate.kind === "person" ? "Waiting for you" : "Not started"} />{gate.text}</span></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** `Outcome texts`: the narrative per framework, written from the ledger, checked for wording, saved and approved by a second person. */
export function LayerB() {
  const me = useMe();
  const qc = useQueryClient();
  const [framework, setFramework] = useState<Framework>("fir_voice");
  const [toggles, setToggles] = useState<Toggles>({ engagement: true, voting: true, evidence_triad: true, anonymise: false });
  const [text, setText] = useState("");
  const [flags, setFlags] = useState<Flag[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [savedText, setSavedText] = useState<string | null>(null);
  // What the current text was generated with: a draft records that, not later changes to the controls.
  const [used, setUsed] = useState<{ framework: Framework; toggles: Toggles } | null>(null);
  // Set synchronously on click, so a double click cannot save the same text twice.
  const saving = useRef(false);
  const runs = useQuery({
    queryKey: ["stewardiq", "layer-b-runs"],
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/reporting/layer-b/runs")).runs,
  });

  // E8 re-check of the edited text, debounced 500 ms.
  useEffect(() => {
    if (!text.trim()) {
      setFlags([]);
      return;
    }
    const t = setTimeout(() => {
      typedApi.POST("/api/stewardship/style/check", { body: { text } }).then(
        (r) => setFlags(((unwrap(r) as { flags: Flag[] }).flags) ?? []),
        () => undefined,
      );
    }, 500);
    return () => clearTimeout(t);
  }, [text]);

  const generate = useMutation({
    mutationFn: async () => unwrap(await typedApi.POST("/api/stewardship/reporting/layer-b", { body: { framework, toggles } })),
    onSuccess: (d) => {
      setText(d.markdown);
      setUsed({ framework: d.framework as Framework, toggles: d.toggles as Toggles });
      setFlags(d.e8_flags as Flag[]);
      setError(null);
    },
    onError: (e: Error) => setError(apiMessage(e)),
  });
  const save = useMutation({
    mutationFn: (markdown: string) =>
      storing(async () => unwrap(await typedApi.POST("/api/stewardship/reporting/layer-b/runs", { body: { ...(used ?? { framework, toggles }), markdown } }))),
    onSuccess: (_run, markdown) => {
      setError(null);
      setSavedText(markdown);
      qc.invalidateQueries({ queryKey: ["stewardiq", "layer-b-runs"] });
    },
    onError: (e: Error) => setError(apiMessage(e)),
    onSettled: () => {
      saving.current = false;
    },
  });
  const saveDraft = () => {
    if (saving.current || text === savedText) return;
    saving.current = true;
    setError(null);
    save.mutate(text);
  };
  // Runs this page has sent a ratify for: their button stays off until the list shows them ratified.
  const [ratifying, setRatifying] = useState<Set<string>>(new Set());
  const ratifyClicked = useRef(new Set<string>());
  const ratify = useMutation({
    mutationFn: (id: string) =>
      storing(async () => unwrap(await typedApi.POST("/api/stewardship/reporting/layer-b/runs/{run_id}/ratify", { params: { path: { run_id: id } } }))),
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["stewardiq", "layer-b-runs"] });
    },
    onError: (e: Error, id) => {
      setError(apiMessage(e));
      ratifyClicked.current.delete(id);
      setRatifying((s) => new Set([...s].filter((x) => x !== id)));
    },
  });
  const ratifyRun = (id: string) => {
    if (ratifyClicked.current.has(id)) return;
    ratifyClicked.current.add(id);
    setError(null);
    setRatifying((s) => new Set(s).add(id));
    ratify.mutate(id);
  };
  const canWrite = !!me && RANK[me.role] >= 1;
  const [pickedRun, setPickedRun] = useState<string | null>(null);
  const pick = useRowPick();
  const run = runs.data?.find((r) => r.report_run_id === pickedRun) ?? null;
  const ratifyPending = ratify.isPending || (run ? ratifying.has(run.report_run_id) : false);
  const mayRatify = run ? canRatify(run, me) : false;
  const selection = useMemo<PanelSelection | null>(() => {
    if (!run) return null;
    return {
      title: `${frameworkLabel(run.framework)}, ${run.created_at?.slice(0, 16).replace("T", " ") ?? ""}`,
      detail: `${run.status}, written by ${run.generated_by}`,
      panes: [{
        id: "ratify",
        label: "Ratify",
        content: (
          <>
            <dl className="rep-line">
              <div><dt>Status</dt><dd>{run.status}</dd></div>
              <div><dt>Written by</dt><dd>{run.generated_by}</dd></div>
              <div><dt>Ratified by</dt><dd>{run.ratified_by ?? "—"}</dd></div>
              <div><dt>Wording check</dt><dd>{run.e8_style_status}</dd></div>
            </dl>
            <div data-box="decision">
              {run.status === "draft" ? (
                <>
                  <button disabled={!mayRatify || ratifyPending} aria-busy={ratifyPending} title={mayRatify ? "Ratify this report" : "Needs an approver who did not write it"} onClick={() => ratifyRun(run.report_run_id)}>Ratify</button>
                  {!mayRatify && <p className="muted">Needs an approver who did not write it.</p>}
                </>
              ) : <p>{run.status === "ratified" ? `Ratified by ${run.ratified_by ?? "—"}.` : `Status: ${run.status}.`}</p>}
            </div>
          </>
        ),
      }],
      tabs: {},
      clearOnEscape: () => setPickedRun(null),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- ratifyRun only touches refs and stable setters
  }, [run, mayRatify, ratifyPending]);
  useContextSelection(selection);

  return (
    <section aria-label="Layer B narrative">
      <h2 className="visually-hidden">Outcome texts</h2>
      <div className="toolbar">
        <label>
          Framework{" "}
          <select id="layer-b-framework" value={framework} onChange={(e) => setFramework(e.target.value as Framework)}>
            {FRAMEWORKS.map((f) => (
              <option key={f.id} value={f.id}>{f.label}</option>
            ))}
          </select>
        </label>
        {TOGGLE_LABELS.map(([k, label]) => (
          <label key={k}>
            <input id={`layer-b-${k}`} type="checkbox" checked={!!toggles[k]} onChange={(e) => setToggles((t) => ({ ...t, [k]: e.target.checked }))} /> {label}
          </label>
        ))}
        <button disabled={!canWrite || generate.isPending} aria-busy={generate.isPending} onClick={() => generate.mutate()}><Icon name="Start" />
          Generate
        </button>
      </div>
      {!canWrite && <p className="muted">Generating and saving a narrative needs the analyst role.</p>}
      <textarea
        id="layer-b-text"
        aria-label="Narrative (Markdown)"
        rows={16}
        style={{ width: "100%", minHeight: "20rem", fontFamily: "var(--font-mono, monospace)" }}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Generate a narrative, then edit it here."
      />
      <div className="toolbar">
        <span role="status" className={flags.length ? "error-text" : "muted"}>Wording check: {e8Label(flags)}</span>
        <button disabled={!canWrite || !text.trim() || save.isPending || text === savedText} aria-busy={save.isPending} onClick={saveDraft}>
          {text === savedText ? "Saved" : "Save draft"}
        </button>
      </div>
      {flags.length > 0 && (
        <ul className="muted">
          {flags.map((f, i) => (
            <li key={i}>
              <strong>{f.phrase}</strong>
              {f.suggestion ? `: ${f.suggestion}` : ""}
            </li>
          ))}
        </ul>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <h3>Report runs</h3>
      {runs.isError && <LoadError what="The saved reports" error={runs.error} />}
      {runs.data && runs.data.length === 0 && <p className="muted">No saved reports yet.</p>}
      {runs.data && runs.data.length > 0 && (
        <div className="table-wrap">
          <table className="data-table stack-on-phone">
            <thead>
              <tr>
                <th>Saved</th>
                <th>Framework</th>
                <th>Status</th>
                <th>Written by</th>
                <th>Ratified by</th>
                <th>Wording</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.report_run_id} data-row aria-selected={pickedRun === r.report_run_id} onClick={() => pick(pickedRun === r.report_run_id, () => setPickedRun(r.report_run_id), () => setPickedRun(null))}>
                  <td data-label="Saved"><button type="button" className="row-pick" aria-expanded={pickedRun === r.report_run_id}>{r.created_at?.slice(0, 16).replace("T", " ")}</button></td>
                  <td data-label="Framework">{frameworkLabel(r.framework)}</td>
                  <td data-label="Status">{r.status}</td>
                  <td data-label="Written by">{r.generated_by}</td>
                  <td data-label="Ratified by">{r.ratified_by ?? "—"}</td>
                  <td data-label="Wording">{r.e8_style_status}</td>
                  <td data-label="Actions">
                    <div className="toolbar">
                      {r.status === "ratified" &&
                        (["md", "pdf", "pptx"] as const).map((fmt) => (
                          <button
                            key={fmt}
                            className="secondary"
                            onClick={(e) => {
                              e.stopPropagation();
                              download(`/layer-b/runs/${encodeURIComponent(r.report_run_id)}/export?format=${fmt}`, `voice_layer_b_${r.framework}_${r.report_run_id}.${fmt}`, setError);
                            }}
                          >
                            Export {fmt.toUpperCase()}
                          </button>
                        ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
