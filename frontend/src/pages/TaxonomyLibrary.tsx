import "../styles/rdLabOverview.css";
import { useEffect, useState } from "react";
import { RdLabHead } from "../components/RdLabHead";
import { api } from "../api/client";
import { ActivityEditorTable } from "../components/ActivityEditorTable";
import { SourceDiscoveryPanel } from "../components/SourceDiscoveryPanel";
import { InspectorModal } from "../components/InspectorModal";
import type {
  ActivityDefinition,
  HoldingsOverlapResult,
  SourceCandidate,
  Taxonomy,
  TaxonomyComparison,
  TaxonomyRef,
  ThemeDefinition,
} from "../types";
import { ThemeCatalogView } from "../components/ThemeCatalogView";
import { errorDetail } from "../lib/themeLayers";
import { METHOD_LABELS } from "../lib/derivationMethods";
import { builtUniverseLine, fundSearchEmptyText } from "../lib/universeBuilder";


const SUB_TABS = [
  { id: "library", label: "Library" },
  { id: "catalog", label: "Theme catalog" },
  { id: "compare", label: "Compare & merge" },
  { id: "universe", label: "Universe builder" },
  { id: "overlap", label: "ETF holdings overlap" },
] as const;

interface Props {
  /** `#/taxonomy/catalog` shows the theme catalog. */
  catalog?: boolean;
  /** The `<tab>` of `#/taxonomy/<tab>`: every sub-tab has its own address now that `#/taxonomy` itself is New theme (spec research-workbench, slice 6). */
  tab?: string;
}

const themeUrl = (id: string) => `#/taxonomy/theme/${encodeURIComponent(id)}`;

export function TaxonomyLibrary({ catalog = false, tab }: Props = {}) {
  const routedTab = SUB_TABS.find((t) => t.id === tab)?.id ?? (catalog ? "catalog" : null);
  const [sub, setSub] = useState<(typeof SUB_TABS)[number]["id"]>(routedTab ?? "library");
  const [taxonomies, setTaxonomies] = useState<Taxonomy[]>([]);
  const [listError, setListError] = useState<string | null>(null);

  async function refreshLibrary() {
    try {
      const res = (await api.listTaxonomies()) as { taxonomies: Taxonomy[] };
      setTaxonomies(res.taxonomies);
      setListError(null);
    } catch (e) {
      setListError(`The taxonomy list could not be loaded: ${errorDetail(e)}`);
    }
  }

  // Reloaded on every sub-tab, so a taxonomy created elsewhere (another tab, the API) shows up in the pickers.
  useEffect(() => {
    refreshLibrary();
  }, [sub]);

  // The address follows the tab: `#/taxonomy/<tab>`; with none it is the Library.
  useEffect(() => {
    setSub(routedTab ?? "library");
  }, [routedTab]);

  function chooseTab(id: (typeof SUB_TABS)[number]["id"]) {
    setSub(id);
    window.location.hash = `#/taxonomy/${id}`;
  }

  return (
    <div className="page scr-page">
      <RdLabHead title="Define theme" purpose="Versioned thematic taxonomies with provenance: draft one from a source, news or transcripts, then review, ratify, compare and merge." />
      <div className="inline-block">
        <button onClick={() => { window.location.hash = "#/taxonomy/authority"; }}>Build from authority sources</button>
      </div>
      <nav className="sub-nav">
        {SUB_TABS.map((t) => (
          <button key={t.id} className={t.id === sub ? "nav-tab active" : "nav-tab"} aria-pressed={t.id === sub} onClick={() => chooseTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
      {listError && <p className="error-text" role="alert">{listError}</p>}
      {sub === "library" && <LibraryView taxonomies={taxonomies} />}
      {sub === "catalog" && <ThemeCatalogView />}
      {sub === "compare" && <CompareMergeView taxonomies={taxonomies} onSaved={refreshLibrary} />}
      {sub === "universe" && <UniverseBuilderView />}
      {sub === "overlap" && <OverlapView />}
    </div>
  );
}

// --- Library: list + detail edit/ratify -----------------------------------

/** One row per taxonomy; its name opens the theme stepper. */
function LibraryView({ taxonomies }: { taxonomies: Taxonomy[] }) {
  if (taxonomies.length === 0) {
    return <p className="help-text">No taxonomies yet — draft one under New theme.</p>;
  }

  return (
    <section className="card">
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Method</th>
              <th>Version</th>
              <th>Status</th>
              <th>Activities</th>
            </tr>
          </thead>
          <tbody>
            {taxonomies.map((t) => (
              <tr key={t.taxonomy_id}>
                <td><a href={themeUrl(t.taxonomy_id)}>{t.name}</a></td>
                <td>{METHOD_LABELS[t.derivation_method]}</td>
                <td>v{t.version}</td>
                <td>
                  <span className="status-dot" data-state={t.status}>
                    {t.status === "ratified" && t.ratified_by ? `ratified by ${t.ratified_by}` : t.status}
                  </span>
                </td>
                <td>{t.theme.activities.length}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// --- Compare & merge ---------------------------------------------------------

function CompareMergeView({ taxonomies, onSaved }: { taxonomies: Taxonomy[]; onSaved: () => void }) {
  const [idA, setIdA] = useState("");
  const [idB, setIdB] = useState("");
  const [comparison, setComparison] = useState<TaxonomyComparison | null>(null);
  const [mergeName, setMergeName] = useState("");
  const [mergeDescription, setMergeDescription] = useState("");
  const [mergeDraft, setMergeDraft] = useState<{ theme: ThemeDefinition; source_notes: string } | null>(null);
  const [mergeActivities, setMergeActivities] = useState<ActivityDefinition[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const taxA = taxonomies.find((t) => t.taxonomy_id === idA);
  const taxB = taxonomies.find((t) => t.taxonomy_id === idB);

  function activityName(id: string): string {
    const fromA = taxA?.theme.activities.find((a) => a.activity_id === id);
    const fromB = taxB?.theme.activities.find((a) => a.activity_id === id);
    return fromA?.name ?? fromB?.name ?? id;
  }

  function refFor(id: string): TaxonomyRef {
    return { taxonomy_id: id, version: null };
  }

  async function compare() {
    if (!idA || !idB) return;
    setBusy(true);
    setError(null);
    setComparison(null);
    try {
      const result = (await api.compareTaxonomies({ a: refFor(idA), b: refFor(idB) })) as TaxonomyComparison;
      setComparison(result);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function merge() {
    if (!idA || !idB || !mergeName) return;
    setBusy(true);
    setError(null);
    setMergeDraft(null);
    try {
      const result = (await api.mergeTaxonomies({
        refs: [refFor(idA), refFor(idB)],
        name: mergeName,
        description: mergeDescription,
      })) as { theme: ThemeDefinition; source_notes: string };
      setMergeDraft(result);
      setMergeActivities(result.theme.activities);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function saveMerge() {
    if (!mergeDraft) return;
    setBusy(true);
    setError(null);
    try {
      await api.createTaxonomy({
        name: mergeName,
        description: mergeDescription,
        derivation_method: "merged",
        theme: { ...mergeDraft.theme, activities: mergeActivities },
        source_notes: mergeDraft.source_notes,
      });
      setMergeDraft(null);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Compare two taxonomies</h2>
      <div className="inline-fields">
        <select aria-label="Taxonomy A" value={idA} onChange={(e) => setIdA(e.target.value)}>
          <option value="">Taxonomy A</option>
          {taxonomies.map((t) => (
            <option key={t.taxonomy_id} value={t.taxonomy_id}>
              {t.name} (v{t.version})
            </option>
          ))}
        </select>
        <select aria-label="Taxonomy B" value={idB} onChange={(e) => setIdB(e.target.value)}>
          <option value="">Taxonomy B</option>
          {taxonomies.map((t) => (
            <option key={t.taxonomy_id} value={t.taxonomy_id}>
              {t.name} (v{t.version})
            </option>
          ))}
        </select>
      </div>
      <button onClick={compare} disabled={busy || !idA || !idB || idA === idB} aria-busy={busy}>
        Compare
      </button>

      {comparison && (
        <div className="detail-cell">
          <p>
            <strong>Unique to A:</strong> {comparison.unique_to_a.map(activityName).join(", ") || "none"}
          </p>
          <p>
            <strong>Unique to B:</strong> {comparison.unique_to_b.map(activityName).join(", ") || "none"}
          </p>
          <p>
            <strong>Likely duplicates:</strong>
          </p>
          <ul>
            {comparison.likely_duplicates.map((d, i) => (
              <li key={i}>
                {activityName(d.activity_a_id)} &harr; {activityName(d.activity_b_id)} — {d.similarity_note}
              </li>
            ))}
            {comparison.likely_duplicates.length === 0 && <li className="muted">none found</li>}
          </ul>
        </div>
      )}

      <h2>Merge into a new taxonomy</h2>
      <label className="field-label">
        Merged taxonomy name
        <input value={mergeName} onChange={(e) => setMergeName(e.target.value)} />
      </label>
      <label className="field-label">
        Description
        <input value={mergeDescription} onChange={(e) => setMergeDescription(e.target.value)} />
      </label>
      <button onClick={merge} disabled={busy || !idA || !idB || idA === idB || !mergeName} aria-busy={busy}>
        Draft merge
      </button>
      {error && <p className="error-text" role="alert">{error}</p>}

      {mergeDraft && (
        <div className="detail-cell">
          <p className="muted">{mergeDraft.source_notes}</p>
          <ActivityEditorTable activities={mergeActivities} onChange={setMergeActivities} />
          <button onClick={saveMerge} disabled={busy} aria-busy={busy}>
            Save merged taxonomy
          </button>
        </div>
      )}
    </section>
  );
}

// --- Universe builder ---------------------------------------------------------

function UniverseBuilderView() {
  const [query, setQuery] = useState("S&P 500");
  const [funds, setFunds] = useState<SourceCandidate[]>([]);
  const [searched, setSearched] = useState<{ search_unreachable: boolean } | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ path: string; company_count: number; sample: unknown[] } | null>(null);

  async function search() {
    setBusy(true);
    setError(null);
    try {
      const res = (await api.discoverTaxonomySources(query)) as { thematic_funds: SourceCandidate[]; search_unreachable: boolean };
      setFunds(res.thematic_funds);
      setSearched(res);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function onHoldingsFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.universeFromHoldings(file);
      setResult(res);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section className="card">
        <h2>1. Find sector/index funds (tool-assisted)</h2>
        <label className="field-label">
          Sector or index name
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. S&amp;P 500, US technology sector" />
        </label>
        <button onClick={search} disabled={busy || !query} aria-busy={busy}>
          Search
        </button>
        <SourceDiscoveryPanel candidates={funds} selected={selected} onToggle={toggle} emptyText={fundSearchEmptyText(searched)} />
        <p className="help-text">
          Fund-provider export formats aren't standardized and several finance domains are unreachable for automated
          fetching, so download the constituents CSV from the fund's site, then upload it below to build the
          company universe.
        </p>
      </section>

      <section className="card">
        <h2>2. Build a company universe from a holdings export</h2>
        <input aria-label="Holdings export (CSV)" type="file" accept=".csv" onChange={onHoldingsFile} disabled={busy} />
        {error && <p className="error-text" role="alert">{error}</p>}
        {result && (
          <>
            <p className="status-text">{builtUniverseLine(result)}</p>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>company_id</th>
                    <th>name</th>
                    <th>ticker</th>
                    <th>sector</th>
                  </tr>
                </thead>
                <tbody>
                  {(result.sample as Record<string, unknown>[]).map((c, i) => (
                    <tr key={i}>
                      <td>{String(c.company_id ?? "")}</td>
                      <td>{String(c.name ?? "")}</td>
                      <td>{String(c.ticker ?? "")}</td>
                      <td>{String(c.sector ?? "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  );
}

// --- ETF holdings overlap ------------------------------------------------------

interface FundEntry {
  name: string;
  path: string;
  file: File;
}

function OverlapView() {
  const [funds, setFunds] = useState<FundEntry[]>([]);
  const [fundName, setFundName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<HoldingsOverlapResult | null>(null);
  const [inspecting, setInspecting] = useState<{ name: string; text: string } | null>(null);

  async function addFund(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !fundName) return;
    const wanted = fundName.trim();
    if (funds.some((f) => f.name.trim() === wanted)) {
      setError(`${wanted} is already in the list. Give this fund another name.`);
      e.target.value = "";
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.rawUpload(file);
      setFunds((prev) => [...prev, { name: fundName, path: res.path, file }]);
      setFundName("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  }

  function removeFund(idx: number) {
    setFunds((prev) => prev.filter((_, i) => i !== idx));
  }

  async function inspect(entry: FundEntry) {
    const text = await entry.file.text();
    setInspecting({ name: entry.name, text });
  }

  async function compute() {
    if (funds.length < 2) return;
    setBusy(true);
    setError(null);
    try {
      const fundMap = Object.fromEntries(funds.map((f) => [f.name, f.path]));
      const res = (await api.computeOverlap(fundMap)) as HoldingsOverlapResult;
      setResult(res);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section className="card">
        <h2>1. Select ETFs/indices to compare</h2>
        <div className="inline-fields">
          <input aria-label="Fund display name" placeholder="Fund display name" value={fundName} onChange={(e) => setFundName(e.target.value)} />
          <input aria-label="Fund holdings export (CSV)" type="file" accept=".csv" onChange={addFund} disabled={busy || !fundName} />
        </div>
        {funds.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Fund</th>
                  <th>File</th>
                  <th></th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {funds.map((f, idx) => (
                  <tr key={idx}>
                    <td>{f.name}</td>
                    <td>{f.file.name}</td>
                    <td>
                      <button className="link-button" onClick={() => inspect(f)}>
                        Inspect holdings
                      </button>
                    </td>
                    <td>
                      <button className="link-button" onClick={() => removeFund(idx)}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <button onClick={compute} disabled={busy || funds.length < 2} aria-busy={busy}>
          Compute holdings overlap
        </button>
        {error && <p className="error-text" role="alert">{error}</p>}
        {inspecting && (
          <InspectorModal title={`${inspecting.name} holdings (raw)`} text={inspecting.text} onClose={() => setInspecting(null)} />
        )}
      </section>

      {result && (
        <section className="card">
          <h2>2. Overlap</h2>
          <p>
            <strong>Core holdings (in every fund):</strong> {result.core_tickers.join(", ") || "none"}
          </p>
          <p>
            <strong>Union of holdings:</strong> {result.union_tickers.length} tickers
          </p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Fund pair</th>
                  <th>Weight-adjusted overlap</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(result.pairwise_overlap_pct).map(([pair, pct]) => (
                  <tr key={pair}>
                    <td>{pair.replace("|", " vs ")}</td>
                    <td>{pct.toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>Holdings inspection</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Ticker</th>
                  <th>Held by</th>
                </tr>
              </thead>
              <tbody>
                {result.union_tickers.map((ticker) => (
                  <tr key={ticker}>
                    <td>{ticker}</td>
                    <td>{(result.ticker_presence[ticker] ?? []).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
