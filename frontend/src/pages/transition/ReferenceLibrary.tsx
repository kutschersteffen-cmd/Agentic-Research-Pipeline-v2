import { useState, type ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { PanelHost, PanelPortal } from "../../components/PanelHost";
import { ScreenHead } from "../../components/ScreenHead";
import { useContextSelection, useShowPanel, type PanelSelection } from "../../lib/contextPanel";
import { useStableCallback } from "../../lib/useStableCallback";
import {
  referenceLibraryApi,
  type EuTaxonomyActivity,
  type EuTaxonomySchemaDraftResponse,
  type ReferenceFramework,
  type ReferenceIndicator,
  type StandardGuide,
} from "../../lib/referenceLibrary";
import "../../styles/referenceLibrary.css";

type TabId = "eutax" | "indicators" | "frameworks" | "crosswalk";

type GuideEntry = Omit<StandardGuide, "concepts"> & { concepts: string[][] };

function StandardGuideModal({
  guides,
  activeKey,
  onSelect,
  onClose,
}: {
  guides: Record<string, GuideEntry>;
  activeKey: string;
  onSelect: (fw: string) => void;
  onClose: () => void;
}) {
  const keys = Object.keys(guides);
  const currentKey = guides[activeKey] ? activeKey : keys[0] ?? "";
  const guide = guides[currentKey];
  if (!guide) return null;
  return (
    <div className="rl-modal-bg" role="dialog" aria-modal="true" aria-label="Standard Overview Guide" onClick={onClose}>
      <div className="rl-modal" onClick={(e) => e.stopPropagation()}>
        <div className="rl-modal-head">
          <div>
            <strong>{guide.title}</strong>
            <div className="muted" style={{ fontSize: 12 }}>{guide.anchor}</div>
          </div>
          <button type="button" onClick={onClose} aria-label="Close guide">✕</button>
        </div>
        <div className="rl-tabs" style={{ padding: "0 18px" }}>
          {keys.map((k) => (
            <button key={k} type="button" aria-selected={k === currentKey} onClick={() => onSelect(k)}>
              {k}
            </button>
          ))}
        </div>
        <div className="rl-modal-body">
          <p style={{ margin: 0 }}>{guide.overview}</p>
          <div>
            <h3 style={{ margin: "0 0 8px", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em" }}>
              Core Definitions
            </h3>
            <dl className="rl-dl">
              {guide.concepts.map(([term, def]) => (
                <div key={term} style={{ display: "contents" }}>
                  <dt>{term}</dt>
                  <dd>{def}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div>
            <h3 style={{ margin: "0 0 6px", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em" }}>
              Assessment Workflow
            </h3>
            <ol style={{ margin: 0, paddingLeft: 18, fontSize: 12.5 }}>
              {guide.workflow.map((step) => <li key={step}>{step}</li>)}
            </ol>
          </div>
          <div>
            <h3 style={{ margin: "0 0 6px", fontSize: 12, textTransform: "uppercase", letterSpacing: "0.06em" }}>
              Key Analyst Pitfalls
            </h3>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5 }}>
              {guide.pitfalls.map((p) => <li key={p}>{p}</li>)}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}

function EuTaxInspector({
  activity,
  draft,
  draftPending,
  draftError,
  installPending,
  installedSchemaId,
  onBuildDraft,
  onInstallSchema,
  onOpenGuide,
}: {
  activity: EuTaxonomyActivity | null;
  draft: EuTaxonomySchemaDraftResponse | null;
  draftPending: boolean;
  draftError: string | null;
  installPending: boolean;
  installedSchemaId: string | null;
  onBuildDraft: (id: number) => void;
  onInstallSchema: (id: number) => void;
  onOpenGuide: () => void;
}) {
  if (!activity) {
    return (
      <div className="rl-inspector" role="group" aria-label="Activity Inspector">
        <div className="rl-inspector-head">
          <span className="rl-inspector-title"><span className="rl-sq" />Activity Inspector</span>
        </div>
        <p className="muted">Select an EU Taxonomy activity row to inspect Legal Scope, Substantial Contribution TSC, and DNSH gates.</p>
      </div>
    );
  }
  const dnshEntries = Object.entries(activity.dnsh ?? {}).filter(([, text]) => Boolean(text));
  return (
    <div className="rl-inspector" role="group" aria-label="Activity Inspector">
      <div className="rl-inspector-head">
        <span className="rl-inspector-title"><span className="rl-sq" />EU Taxonomy Inspector</span>
        <button type="button" onClick={onOpenGuide}>EU Tax Guide</button>
      </div>
      <div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 4 }}>
          <span className="rl-badge run">{activity.obj}</span>
          <span className="rl-badge">{activity.sector}</span>
          {(activity.nace ?? []).slice(0, 4).map((c) => <span key={c} className="rl-badge">{c}</span>)}
        </div>
        <strong>{activity.name}</strong>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" disabled={draftPending} onClick={() => onBuildDraft(activity.id)}>
          {draftPending ? "Drafting schema…" : "Generate Schema Draft →"}
        </button>
        <button type="button" disabled={installPending} onClick={() => onInstallSchema(activity.id)}>
          {installPending ? "Installing…" : "Install in Schema Workbench"}
        </button>
        <a href="#/definitions/extraction" style={{ alignSelf: "center", fontSize: 12 }}>Open Schema Workbench</a>
      </div>
      {installedSchemaId && (
        <p className="muted" role="status" style={{ margin: 0, fontSize: 12 }}>
          Installed <code>{installedSchemaId}</code> in <a href="#/definitions/extraction">Schema Workbench →</a>
        </p>
      )}
      {draftError && <p className="error-text" role="alert">{draftError}</p>}
      {draft && draft.activity_id === activity.id && (
        <div className="rl-draft-box">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <strong style={{ fontSize: 12 }}>Generated DataPointSchema ({draft.fields.length} fields)</strong>
            <button
              type="button"
              onClick={() => navigator.clipboard?.writeText(JSON.stringify(draft, null, 2))}
            >
              Copy JSON
            </button>
          </div>
          <code style={{ fontSize: 11 }}>{draft.schema_id}</code>
          <ul className="rl-draft-fields">
            {draft.fields.map((f) => (
              <li key={f.field_id}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                  <strong>{f.name}</strong>
                  <span className="rl-badge">{f.derived_rule ? "derived:all_of" : f.data_type}</span>
                </div>
                <code style={{ fontSize: 10.5, color: "var(--arp-ink3)" }}>{f.field_id}</code>
              </li>
            ))}
          </ul>
        </div>
      )}
      <dl className="rl-dl">
        <dt>Legal Scope</dt>
        <dd>{activity.desc || "—"}</dd>
        <dt>Substantial Contribution</dt>
        <dd>{activity.tsc || "—"}</dd>
        {dnshEntries.map(([obj, text]) => (
          <div key={obj} style={{ display: "contents" }}>
            <dt>DNSH · {obj}</dt>
            <dd>{text}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function IndicatorInspector({
  indicator,
  onOpenGuide,
}: {
  indicator: ReferenceIndicator | null;
  onOpenGuide: (fw: string) => void;
}) {
  if (!indicator) {
    return (
      <div className="rl-inspector" role="group" aria-label="Indicator Methodology Inspector">
        <div className="rl-inspector-head">
          <span className="rl-inspector-title"><span className="rl-sq" />Methodology Inspector</span>
        </div>
        <p className="muted">Select an indicator row to inspect its assessment question, scoring criteria, evidence sources, and crosswalks.</p>
      </div>
    );
  }
  return (
    <div className="rl-inspector" role="group" aria-label="Indicator Methodology Inspector">
      <div className="rl-inspector-head">
        <span className="rl-inspector-title"><span className="rl-sq" />{indicator.code}</span>
        <button type="button" onClick={() => onOpenGuide(indicator.fw)}>{indicator.fw} Guide</button>
      </div>
      <div>
        <strong>{indicator.name}</strong>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
          <span className="rl-badge run">{indicator.fw}</span>
          <span className="rl-badge">{indicator.pillar}</span>
          <span className="rl-badge">{indicator.type}</span>
          {indicator.mandatory && <span className="rl-badge">Mandatory</span>}
        </div>
      </div>
      <dl className="rl-dl">
        <dt>Question</dt><dd>{indicator.assessmentQuestion || indicator.formula || "—"}</dd>
        <dt>Scoring</dt><dd>{indicator.scoringCriteria || `${indicator.passOp} ${String(indicator.passValue)}`}</dd>
        <dt>Level / Gate</dt><dd>{indicator.levelGate || "—"}</dd>
        <dt>Evidence</dt><dd>{indicator.evidenceSources || "—"}</dd>
        <dt>Edge Cases</dt><dd>{indicator.edgeCases || "—"}</dd>
        <dt>Crosswalk</dt><dd>{indicator.mapsTo || "—"}</dd>
        <dt>Reg. Refs</dt><dd>{indicator.regulatoryRefs || "—"}</dd>
      </dl>
    </div>
  );
}

function FrameworkInspector({
  framework,
  onOpenGuide,
}: {
  framework: ReferenceFramework | null;
  onOpenGuide: (fw: string) => void;
}) {
  if (!framework) {
    return (
      <div className="rl-inspector" role="group" aria-label="Standard Inspector">
        <div className="rl-inspector-head">
          <span className="rl-inspector-title"><span className="rl-sq" />Standard Inspector</span>
        </div>
        <p className="muted">Select a standard to inspect its methodology, aggregation rule, and evidence policy.</p>
      </div>
    );
  }
  return (
    <div className="rl-inspector" role="group" aria-label="Standard Inspector">
      <div className="rl-inspector-head">
        <span className="rl-inspector-title"><span className="rl-sq" />{framework.short}</span>
        <button type="button" onClick={() => onOpenGuide(framework.id)}>Open Guide</button>
      </div>
      <div>
        <strong>{framework.name}</strong>
        <div className="muted" style={{ fontSize: 12 }}>{framework.body} · {framework.version}</div>
      </div>
      <dl className="rl-dl">
        <dt>Structure</dt><dd>{framework.structure || "—"}</dd>
        <dt>Methodology</dt><dd>{framework.methodologySummary || framework.summary || "—"}</dd>
        <dt>Aggregation</dt><dd>{framework.aggregationRule || "—"}</dd>
        <dt>Evidence</dt><dd>{framework.evidencePolicy || "—"}</dd>
        <dt>Crosswalks</dt><dd>{(framework.crosswalks ?? []).join(", ") || "—"}</dd>
      </dl>
    </div>
  );
}

// One selection, so publishing never repeats; the page draws the inspector into the tab (see PanelHost).
const INSPECTOR_SELECTION: PanelSelection = {
  title: "Reference Library",
  tabs: {},
  panes: [{ id: "rl-inspector", label: "Inspector", content: <PanelHost id="rl-inspector" /> }],
};

/** `#/transition/reference`: Design Studio Institutional Reference Library, Crosswalk & EU Taxonomy Catalog. The inspector of the
 * picked row is the "Inspector" tab of the right pane (spec workbench-shell 3.6). */
export function ReferenceLibrary() {
  const [tab, setTab] = useState<TabId>("eutax");
  const [fwFilter, setFwFilter] = useState<string>("All");
  const [indSearch, setIndSearch] = useState<string>("");
  const [euObj, setEuObj] = useState<string>("All");
  const [euSector, setEuSector] = useState<string>("All");
  const [euNace, setEuNace] = useState<string>("");
  const [euSearch, setEuSearch] = useState<string>("");
  const [selectedEuId, setSelectedEuId] = useState<number | null>(null);
  const [selectedIndKey, setSelectedIndKey] = useState<string | null>(null);
  const [selectedFwId, setSelectedFwId] = useState<string | null>(null);
  const [guideOpen, setGuideOpen] = useState<string | null>(null);
  useContextSelection(INSPECTOR_SELECTION);
  const showPanel = useShowPanel();
  const pick = (select: () => void) => { select(); showPanel(); };

  const libQuery = useQuery({
    queryKey: ["design-studio", "reference-library", fwFilter, indSearch],
    queryFn: () =>
      referenceLibraryApi.getLibrary({
        framework: fwFilter === "All" ? undefined : fwFilter,
        q: indSearch.trim() || undefined,
      }),
  });

  const euQuery = useQuery({
    queryKey: ["design-studio", "eu-taxonomy", euObj, euSector, euNace, euSearch],
    queryFn: () =>
      referenceLibraryApi.getEuTaxonomy({
        objective: euObj === "All" ? undefined : euObj,
        sector: euSector === "All" ? undefined : euSector,
        nace: euNace.trim() || undefined,
        q: euSearch.trim() || undefined,
      }),
  });

  const cwQuery = useQuery({
    queryKey: ["design-studio", "crosswalk", fwFilter],
    enabled: tab === "crosswalk",
    queryFn: () => referenceLibraryApi.getCrosswalk(fwFilter === "All" ? undefined : fwFilter),
  });

  const draftMutation = useMutation({
    mutationFn: (activityId: number) => referenceLibraryApi.buildEuTaxSchemaDraft(activityId),
  });

  const installMutation = useMutation({
    mutationFn: (activityId: number) => referenceLibraryApi.installEuTaxSchema(activityId),
  });

  const activities = euQuery.data?.activities ?? [];
  const selectedEu = activities.find((a) => a.id === selectedEuId) ?? activities[0] ?? null;

  const indicators = libQuery.data?.indicators ?? [];
  const selectedInd = indicators.find((i) => i.key === selectedIndKey) ?? indicators[0] ?? null;

  const frameworks = libQuery.data?.frameworks ?? [];
  const selectedFw = frameworks.find((f) => f.id === selectedFwId) ?? frameworks[0] ?? null;

  const guides = libQuery.data?.guides ?? {};
  const buildDraft = useStableCallback((id: number) => draftMutation.mutate(id));
  const installSchema = useStableCallback((id: number) => installMutation.mutate(id));
  const inspector: ReactNode =
    tab === "eutax" ? (
      <EuTaxInspector
        activity={selectedEu}
        draft={draftMutation.data ?? null}
        draftPending={draftMutation.isPending}
        draftError={draftMutation.isError ? (draftMutation.error as Error).message : installMutation.isError ? (installMutation.error as Error).message : null}
        installPending={installMutation.isPending}
        installedSchemaId={installMutation.data?.schema_id ?? null}
        onBuildDraft={buildDraft}
        onInstallSchema={installSchema}
        onOpenGuide={() => setGuideOpen("EU_TAX")}
      />
    ) : tab === "indicators" ? (
      <IndicatorInspector indicator={selectedInd} onOpenGuide={(fw) => setGuideOpen(fw)} />
    ) : tab === "frameworks" ? (
      <FrameworkInspector framework={selectedFw} onOpenGuide={(fw) => setGuideOpen(fw)} />
    ) : (
      <p className="muted">The crosswalk matrix has no inspector. Pick a row on another tab.</p>
    );
  const fwIds = ["All", "TPI", "TPT", "TCFD", "TNFD", "SBTN", "EU_TAX", "EuGBS_ICMA"];

  return (
    <div className="page ti-page scr-page ds-page rl-page">
      <ScreenHead
        reportTitle
        crumbs={[["Reference Library"]]}
        title="Reference Library & Crosswalk"
        lead="Curated sustainable-finance standards (7 frameworks, 127 enriched indicators), on-demand overview guides, and all 242 official European Commission EU Taxonomy Activity × Objective definitions wired to Schema Workbench."
        aside={
          <button
            type="button"
            onClick={() => setGuideOpen(tab === "eutax" ? "EU_TAX" : fwFilter !== "All" ? fwFilter : "TPI")}
          >
            Standard Guides ({Object.keys(guides).length || 7})
          </button>
        }
      />

      <PanelPortal id="rl-inspector">{inspector}</PanelPortal>
      <div className="rl-tabs" role="tablist" aria-label="Reference Library sections">
        <button type="button" role="tab" aria-selected={tab === "eutax"} onClick={() => setTab("eutax")}>
          EU Taxonomy Activities ({euQuery.data?.total ?? 242})
        </button>
        <button type="button" role="tab" aria-selected={tab === "indicators"} onClick={() => setTab("indicators")}>
          Indicator Bank ({libQuery.data?.total_indicators ?? 127})
        </button>
        <button type="button" role="tab" aria-selected={tab === "frameworks"} onClick={() => setTab("frameworks")}>
          Standards Catalog ({libQuery.data?.total_frameworks ?? 7})
        </button>
        <button type="button" role="tab" aria-selected={tab === "crosswalk"} onClick={() => setTab("crosswalk")}>
          Crosswalk Matrix
        </button>
      </div>

      {tab === "eutax" && (
        <>
          <div className="rl-toolbar">
            <select aria-label="Filter by EU Taxonomy objective" value={euObj} onChange={(e) => setEuObj(e.target.value)}>
              <option value="All">All Objectives</option>
              {(euQuery.data?.objectives ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
            <select aria-label="Filter by sector" value={euSector} onChange={(e) => setEuSector(e.target.value)}>
              <option value="All">All Sectors</option>
              {(euQuery.data?.sectors ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <input
              aria-label="Filter by NACE code"
              placeholder="NACE (e.g. D35, C23)"
              value={euNace}
              onChange={(e) => setEuNace(e.target.value)}
            />
            <input
              aria-label="Search EU Taxonomy activities"
              placeholder="Search activity name or scope…"
              value={euSearch}
              onChange={(e) => setEuSearch(e.target.value)}
              style={{ minWidth: 220 }}
            />
          </div>
          {euQuery.isPending && <p className="muted" role="status">Loading EU Taxonomy catalog…</p>}
          {euQuery.isError && <p className="error-text" role="alert">Failed to load EU Taxonomy catalog: {(euQuery.error as Error).message}</p>}
          {euQuery.data && (
            <div className="rl-split">
              <div className="rl-list">
                <table className="rl-table">
                  <thead>
                    <tr><th>Objective</th><th>Activity</th><th>Sector</th><th>NACE</th></tr>
                  </thead>
                  <tbody>
                    {activities.map((a) => (
                      <tr
                        key={a.id}
                        data-selected={selectedEu?.id === a.id}
                        onClick={() => pick(() => setSelectedEuId(a.id))}
                      >
                        <td><span className="rl-badge run">{a.obj}</span></td>
                        <td><button type="button" className="link-button"><strong>{a.name}</strong></button></td>
                        <td>{a.sector}</td>
                        <td>{(a.nace ?? []).slice(0, 3).join(", ") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      {tab === "indicators" && (
        <>
          <div className="rl-toolbar">
            <div className="rl-chips" role="group" aria-label="Filter by framework">
              {fwIds.map((fw) => (
                <button
                  key={fw}
                  type="button"
                  className="rl-chip"
                  aria-pressed={fwFilter === fw}
                  onClick={() => setFwFilter(fw)}
                >
                  {fw}
                </button>
              ))}
            </div>
            <input
              aria-label="Search indicators"
              placeholder="Search code, name, methodology…"
              value={indSearch}
              onChange={(e) => setIndSearch(e.target.value)}
              style={{ minWidth: 220 }}
            />
          </div>
          {libQuery.isPending && <p className="muted" role="status">Loading reference indicators…</p>}
          {libQuery.isError && <p className="error-text" role="alert">Failed to load reference library: {(libQuery.error as Error).message}</p>}
          {libQuery.data && (
            <div className="rl-split">
              <div className="rl-list">
                <table className="rl-table">
                  <thead>
                    <tr><th>Code</th><th>Indicator</th><th>Pillar</th><th>Type</th><th>Crosswalk</th></tr>
                  </thead>
                  <tbody>
                    {indicators.map((ind) => (
                      <tr
                        key={ind.key}
                        data-selected={selectedInd?.key === ind.key}
                        onClick={() => pick(() => setSelectedIndKey(ind.key))}
                      >
                        <td><span className="rl-badge run">{ind.code}</span></td>
                        <td><button type="button" className="link-button"><strong>{ind.name}</strong></button></td>
                        <td>{ind.pillar}</td>
                        <td>{ind.type}</td>
                        <td>{ind.mapsTo || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      {tab === "frameworks" && (
        <div className="rl-split">
          <div className="rl-list">
            <table className="rl-table">
              <thead>
                <tr><th>Standard</th><th>Domain</th><th>Body</th><th>Version</th><th>Status</th></tr>
              </thead>
              <tbody>
                {frameworks.map((fw) => (
                  <tr
                    key={fw.id}
                    data-selected={selectedFw?.id === fw.id}
                    onClick={() => pick(() => setSelectedFwId(fw.id))}
                  >
                    <td><button type="button" className="link-button"><strong>{fw.short}</strong></button><div className="muted" style={{ fontSize: 11.5 }}>{fw.name}</div></td>
                    <td><span className="rl-badge">{fw.domain}</span></td>
                    <td>{fw.body}</td>
                    <td>{fw.version}</td>
                    <td>{fw.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "crosswalk" && (
        <>
          <div className="rl-toolbar">
            <div className="rl-chips" role="group" aria-label="Filter crosswalk by source framework">
              {fwIds.map((fw) => (
                <button
                  key={fw}
                  type="button"
                  className="rl-chip"
                  aria-pressed={fwFilter === fw}
                  onClick={() => setFwFilter(fw)}
                >
                  {fw}
                </button>
              ))}
            </div>
          </div>
          {cwQuery.isPending && <p className="muted" role="status">Loading crosswalk…</p>}
          {cwQuery.isError && <p className="error-text" role="alert">Failed to load crosswalk: {(cwQuery.error as Error).message}</p>}
          {cwQuery.data && (
            <table className="rl-table">
              <thead>
                <tr><th>Source</th><th>Framework</th><th>Indicator</th><th>Maps To</th><th>Pillar</th></tr>
              </thead>
              <tbody>
                {cwQuery.data.edges.map((e, idx) => (
                  <tr key={`${e.source_code}-${e.target_ref}-${idx}`}>
                    <td><span className="rl-badge run">{e.source_code}</span></td>
                    <td>{e.source_fw}</td>
                    <td>{e.source_name}</td>
                    <td><span className="rl-badge">{e.target_ref}</span></td>
                    <td>{e.pillar}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}

      {guideOpen && (
        <StandardGuideModal
          guides={guides}
          activeKey={guideOpen}
          onSelect={(fw) => setGuideOpen(fw)}
          onClose={() => setGuideOpen(null)}
        />
      )}
    </div>
  );
}
