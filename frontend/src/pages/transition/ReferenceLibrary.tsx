import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { PanelHost, PanelPortal } from "../../components/PanelHost";
import { ScreenHead } from "../../components/ScreenHead";
import { PanelHideContext, PANEL_DOCKED, useContextSelection, useShowPanel, type PanelSelection } from "../../lib/contextPanel";
import { schemaHref } from "../../lib/schemaAddress";
import { useNarrow } from "../../lib/useNarrow";
import {
  referenceLibraryApi,
  type EuTaxonomyActivity,
  type ReferenceFramework,
  type ReferenceIndicator,
  type StandardGuide,
} from "../../lib/referenceLibrary";
import "../../styles/referenceLibrary.css";
import { Icon } from "../../components/Icon";
import { LoadError } from "../../components/LoadError";
import { apiMessage } from "../../lib/apiError";
import { GAP } from "../../lib/gap";

type TabId = "standards" | "indicators" | "activities" | "crosswalk";
type Guide = Omit<StandardGuide, "concepts"> & { concepts: string[][] };

const TABS: { id: TabId; label: string; help: string }[] = [
  { id: "standards", label: "Standards Catalog", help: "The sustainable-finance standards ARP knows. Click one to read what it is and how it works." },
  { id: "indicators", label: "Indicator Bank", help: "What each standard asks of a company. Click an indicator for its question, scoring and evidence." },
  { id: "activities", label: "Taxonomy Activities", help: "Every EU Taxonomy activity with its legal criteria. Click one to read them." },
  { id: "crosswalk", label: "Crosswalk", help: "Which requirement of another standard each indicator maps to. Click a row for the indicator." },
];

const OBJECTIVES: Record<string, string> = {
  CCM: "Climate change mitigation",
  CCA: "Climate change adaptation",
  WTR: "Water and marine resources",
  CE: "Circular economy",
  PPC: "Pollution prevention",
  BIO: "Biodiversity",
};
const objectiveName = (code: string) => OBJECTIVES[code] ?? code;

function Facts({ rows }: { rows: [string, string | undefined][] }) {
  return (
    <dl className="rl-dl">
      {rows.map(([term, text]) => (
        <div key={term} className="rl-fact"><dt>{term}</dt><dd>{text || "—"}</dd></div>
      ))}
    </dl>
  );
}

function StandardInspector({ standard, guide, onIndicators, onActivities }: {
  standard: ReferenceFramework; guide: Guide | undefined; onIndicators: () => void; onActivities: () => void;
}) {
  return (
    <div className="rl-inspector" role="group" aria-label="Standard Inspector">
      <div>
        <strong>{standard.name}</strong>
        <div className="muted">{standard.body}{GAP}{standard.version}</div>
      </div>
      <div className="rl-actions">
        <button type="button" onClick={onIndicators}>Show indicators</button>
        {standard.id === "EU_TAX" && <button type="button" onClick={onActivities}>Show activities</button>}
      </div>
      <p>{guide?.overview || standard.summary}</p>
      <Facts rows={[
        ["Structure", standard.structure],
        ["Scoring", standard.aggregationRule],
        ["Evidence", standard.evidencePolicy],
        ["Related to", standard.crosswalks?.join(", ")],
      ]} />
      {guide && (
        <>
          <h3>Key terms</h3>
          <Facts rows={guide.concepts.map(([term, text]) => [term, text])} />
          <h3>How it is assessed</h3>
          <ol>{guide.workflow.map((step) => <li key={step}>{step.replace(/^\d+\.\s*/, "")}</li>)}</ol>
          <h3>Common mistakes</h3>
          <ul>{guide.pitfalls.map((p) => <li key={p}>{p}</li>)}</ul>
        </>
      )}
    </div>
  );
}

function IndicatorInspector({ indicator }: { indicator: ReferenceIndicator }) {
  return (
    <div className="rl-inspector" role="group" aria-label="Indicator Methodology Inspector">
      <div>
        <strong>{indicator.name}</strong>
        <div className="muted">{[indicator.code, indicator.pillar, indicator.mandatory && "Mandatory"].filter(Boolean).join(GAP)}</div>
      </div>
      <Facts rows={[
        ["Question", indicator.assessmentQuestion || indicator.formula],
        ["Scoring", indicator.scoringCriteria || `${indicator.passOp} ${String(indicator.passValue)}`],
        ["Level", indicator.levelGate],
        ["Evidence", indicator.evidenceSources],
        ["Edge cases", indicator.edgeCases],
        ["Maps to", indicator.mapsTo],
        ["Legal text", indicator.regulatoryRefs],
      ]} />
    </div>
  );
}

/** One activity's legal text and the one thing to do with it: turn it into an extraction schema. Keyed by activity. */
function ActivityInspector({ activity }: { activity: EuTaxonomyActivity }) {
  const add = useMutation({ mutationFn: () => referenceLibraryApi.installEuTaxSchema(activity.id) });
  return (
    <div className="rl-inspector" role="group" aria-label="Activity Inspector">
      <div>
        <strong>{activity.name}</strong>
        <div className="muted">{[objectiveName(activity.obj), activity.sector, (activity.nace ?? []).join(", ")].filter(Boolean).join(GAP)}</div>
      </div>
      <div className="rl-actions">
        {add.data
          ? <a href={schemaHref(add.data.schema_id ?? "")}>Open the schema</a>
          : <button type="button" disabled={add.isPending} aria-busy={add.isPending} onClick={() => add.mutate()}><Icon name="Add" />Create schema</button>}
        <span className="muted" role="status">
          {add.data ? "Saved as a draft in the Schema Workbench." : "Turns the criteria below into questions Argus can answer from company reports."}
        </span>
      </div>
      {add.isError && <p className="error-text" role="alert">{apiMessage(add.error)}</p>}
      <Facts rows={[
        ["What counts", activity.desc],
        ["Substantial contribution", activity.tsc],
        ...Object.entries(activity.dnsh ?? {}).filter(([, text]) => text)
          .map(([code, text]): [string, string] => [`No significant harm: ${objectiveName(code)}`, text]),
      ]} />
    </div>
  );
}

/** A list with fixed columns that scrolls inside its own frame, so a filter never moves the page. A click on a row picks it. */
function PickTable<T>({ label, columns, rows, idOf, picked, onPick }: {
  label: string;
  columns: { head: string; width: string; cell: (row: T) => ReactNode }[];
  rows: T[];
  idOf: (row: T, index: number) => string;
  picked: string | null;
  onPick: (id: string, row: T) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  // The pick opens the right pane, which narrows the list and makes its rows taller: keep the picked row in sight.
  useEffect(() => {
    if (!picked || !list.current || typeof ResizeObserver === "undefined") return;
    const keep = new ResizeObserver(() => list.current?.querySelector('[data-selected="true"]')?.scrollIntoView({ block: "nearest" }));
    keep.observe(list.current);
    return () => keep.disconnect();
  }, [picked]);
  return (
    <div className="rl-list" ref={list}>
      <table className="rl-table" aria-label={label}>
        <colgroup>{columns.map((c) => <col key={c.head} style={{ width: c.width }} />)}</colgroup>
        <thead><tr>{columns.map((c) => <th key={c.head}>{c.head}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, i) => {
            const id = idOf(row, i);
            return (
              <tr key={id} data-selected={picked === id} onClick={() => onPick(id, row)}>
                {columns.map((c, n) => <td key={c.head}>{n === 0 ? <button type="button" className="link-button">{c.cell(row)}</button> : c.cell(row)}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
      {rows.length === 0 && <p className="muted rl-none">Nothing matches these filters.</p>}
    </div>
  );
}

// One selection, so publishing never repeats; the page draws the inspector into the tab (see PanelHost).
const INSPECTOR_SELECTION: PanelSelection = {
  title: "Reference Library",
  tabs: {},
  panes: [{ id: "rl-inspector", label: "Inspector", content: <PanelHost id="rl-inspector" /> }],
};

/** `#/transition/reference[?tab=<tab>&standard=<id>]`: the standards, their indicators, the EU Taxonomy activities and the crosswalk.
 * The picked row is explained in the "Inspector" tab of the right pane (spec workbench-shell 3.6). */
export function ReferenceLibrary() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((t) => t.id === params.get("tab")) ?? TABS[0];
  const standard = params.get("standard") ?? "";
  const [picked, setPicked] = useState<Partial<Record<TabId, string>>>({});
  const [crosswalkCode, setCrosswalkCode] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [objective, setObjective] = useState("");
  const [sector, setSector] = useState("");
  const [nace, setNace] = useState("");
  const [activitySearch, setActivitySearch] = useState("");
  useContextSelection(INSPECTOR_SELECTION);
  const showPanel = useShowPanel();
  const hidePanel = useContext(PanelHideContext);
  const docked = useNarrow(PANEL_DOCKED);

  const go = (id: TabId, std = standard) => setParams({ tab: id, ...(std && { standard: std }) });
  /** From a standard to its list: without old searches, and with the pane closed where it would cover that list. */
  const goFromPane = (id: TabId, std?: string) => {
    setSearch("");
    setActivitySearch("");
    go(id, std);
    if (!docked) hidePanel();
  };
  const pick = (id: string) => { setPicked((now) => ({ ...now, [tab.id]: id })); showPanel(); };
  // A crosswalk row number means another row once the standard changes.
  useEffect(() => { setPicked((now) => ({ ...now, crosswalk: undefined })); setCrosswalkCode(null); }, [standard]);

  const library = useQuery({ queryKey: ["design-studio", "reference-library"], queryFn: () => referenceLibraryApi.getLibrary() });
  const found = useQuery({
    queryKey: ["design-studio", "reference-library", standard, search.trim()],
    queryFn: () => referenceLibraryApi.getLibrary({ framework: standard || undefined, q: search.trim() || undefined }),
    enabled: tab.id === "indicators",
    placeholderData: keepPreviousData,
  });
  const taxonomy = useQuery({
    queryKey: ["design-studio", "eu-taxonomy", objective, sector, nace.trim(), activitySearch.trim()],
    queryFn: () => referenceLibraryApi.getEuTaxonomy({
      objective: objective || undefined, sector: sector || undefined, nace: nace.trim() || undefined, q: activitySearch.trim() || undefined,
    }),
    enabled: tab.id === "activities",
    placeholderData: keepPreviousData,
  });
  const crosswalk = useQuery({
    queryKey: ["design-studio", "crosswalk", standard],
    queryFn: () => referenceLibraryApi.getCrosswalk(standard || undefined),
    enabled: tab.id === "crosswalk",
    placeholderData: keepPreviousData,
  });

  const standards = library.data?.frameworks ?? [];
  const shortName = (id: string) => standards.find((s) => s.id === id)?.short ?? id;
  const indicators = found.data?.indicators ?? [];
  const activities = taxonomy.data?.activities ?? [];
  const edges = crosswalk.data?.edges ?? [];

  const pickedStandard = standards.find((s) => s.id === picked.standards);
  const pickedIndicator = tab.id === "crosswalk"
    ? library.data?.indicators.find((i) => i.code === crosswalkCode)
    : library.data?.indicators.find((i) => i.key === picked.indicators);
  const pickedActivity = activities.find((a) => String(a.id) === picked.activities);
  const guides = library.data?.guides as Record<string, Guide> | undefined;
  const inspector =
    tab.id === "standards" && pickedStandard ? (
      <StandardInspector
        standard={pickedStandard} guide={guides?.[pickedStandard.id]}
        onIndicators={() => goFromPane("indicators", pickedStandard.id)} onActivities={() => goFromPane("activities")}
      />
    ) : tab.id === "activities" && pickedActivity ? <ActivityInspector key={pickedActivity.id} activity={pickedActivity} />
      : (tab.id === "indicators" || tab.id === "crosswalk") && pickedIndicator ? <IndicatorInspector indicator={pickedIndicator} />
        : <p className="muted">Click a row to read about it here.</p>;

  const active = { standards: library, indicators: found, activities: taxonomy, crosswalk }[tab.id];
  const count = { standards: standards.length, indicators: indicators.length, activities: activities.length, crosswalk: edges.length }[tab.id];
  const standardFilter = (
    <select aria-label="Standard" value={standard} onChange={(e) => setParams({ tab: tab.id, ...(e.target.value && { standard: e.target.value }) })}>
      <option value="">All standards</option>
      {standards.map((s) => <option key={s.id} value={s.id}>{s.short}</option>)}
    </select>
  );

  return (
    <div className="page ti-page scr-page ds-page rl-page">
      <ScreenHead reportTitle title="Reference Library" />
      <PanelPortal id="rl-inspector">{inspector}</PanelPortal>
      <div className="tabs rl-tabs" role="tablist" aria-label="Reference Library sections">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={t.id === tab.id} onClick={() => go(t.id)}>{t.label}</button>
        ))}
      </div>
      <p className="muted rl-help">{tab.help}</p>
      <div className="rl-toolbar">
        {(tab.id === "indicators" || tab.id === "crosswalk") && standardFilter}
        {tab.id === "indicators" && (
          <input type="search" aria-label="Search indicators" placeholder="Search indicators" value={search} onChange={(e) => setSearch(e.target.value)} />
        )}
        {tab.id === "activities" && (
          <>
            <select aria-label="Objective" value={objective} onChange={(e) => setObjective(e.target.value)}>
              <option value="">All objectives</option>
              {(taxonomy.data?.objectives ?? []).map((o) => <option key={o} value={o}>{objectiveName(o)}</option>)}
            </select>
            <select aria-label="Sector" value={sector} onChange={(e) => setSector(e.target.value)}>
              <option value="">All sectors</option>
              {(taxonomy.data?.sectors ?? []).map((s) => <option key={s}>{s}</option>)}
            </select>
            <input aria-label="NACE code" placeholder="NACE, e.g. D35" value={nace} onChange={(e) => setNace(e.target.value)} />
            <input type="search" aria-label="Search activities" placeholder="Search" value={activitySearch} onChange={(e) => setActivitySearch(e.target.value)} />
          </>
        )}
        <span className="muted rl-count" role="status">{active.data ? <span className="visually-hidden">{`${count} shown`}</span> : active.isPending ? <span className="loading">Loading…</span> : ""}</span>
      </div>
      {active.isError && <LoadError what="This list" error={active.error} />}

      {tab.id === "standards" && library.data && (
        <PickTable
          label="Standards" rows={standards} idOf={(s) => s.id} picked={picked.standards ?? null} onPick={pick}
          columns={[
            { head: "Standard", width: "16%", cell: (s) => <strong>{s.short}</strong> },
            { head: "What it is", width: "46%", cell: (s) => <>{s.name}<div className="muted rl-sub">{s.summary}</div></> },
            { head: "Topic", width: "16%", cell: (s) => s.domain },
            { head: "Published by", width: "22%", cell: (s) => s.body },
          ]}
        />
      )}
      {tab.id === "indicators" && found.data && (
        <PickTable
          label="Indicators" rows={indicators} idOf={(i) => i.key} picked={picked.indicators ?? null} onPick={pick}
          columns={[
            { head: "Indicator", width: "46%", cell: (i) => i.name },
            { head: "Code", width: "16%", cell: (i) => i.code },
            { head: "Section", width: "20%", cell: (i) => i.pillar },
            { head: "Maps to", width: "18%", cell: (i) => i.mapsTo || "—" },
          ]}
        />
      )}
      {tab.id === "activities" && taxonomy.data && (
        <PickTable
          label="EU Taxonomy activities" rows={activities} idOf={(a) => String(a.id)} picked={picked.activities ?? null} onPick={pick}
          columns={[
            { head: "Activity", width: "44%", cell: (a) => a.name },
            { head: "Objective", width: "22%", cell: (a) => objectiveName(a.obj) },
            { head: "Sector", width: "20%", cell: (a) => a.sector },
            { head: "NACE", width: "14%", cell: (a) => (a.nace ?? []).slice(0, 3).join(", ") || "—" },
          ]}
        />
      )}
      {tab.id === "crosswalk" && crosswalk.data && (
        <PickTable
          label="Crosswalk" rows={edges} idOf={(e, i) => `${e.source_code} ${e.target_ref} ${i}`} picked={picked.crosswalk ?? null}
          onPick={(id, e) => { setCrosswalkCode(e.source_code); pick(id); }}
          columns={[
            { head: "Indicator", width: "44%", cell: (e) => e.source_name },
            { head: "Standard", width: "16%", cell: (e) => shortName(e.source_fw) },
            { head: "Code", width: "18%", cell: (e) => e.source_code },
            { head: "Maps to", width: "22%", cell: (e) => e.target_ref },
          ]}
        />
      )}
    </div>
  );
}
