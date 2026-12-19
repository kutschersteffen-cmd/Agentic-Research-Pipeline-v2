import "../styles/workspacePage.css";
import "../styles/themeLab.css";
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "../api/client";
import { SignalChart } from "../components/workbench/SignalChart";
import { ThemeConcentrationPanel } from "../components/ThemeConcentrationPanel";
import { WorkspaceHead } from "../components/WorkspaceHead";
import { activatable } from "../lib/activatable";
import { PanelShowContext, useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { labHref, labSelection } from "../lib/themeFlow";
import { flaggedFirst, latestThemes, signalOf } from "../lib/themeLab";
import { flagLabel, flagLine, one, statusLabel } from "../lib/radar";
import { errorDetail } from "../lib/themeLayers";
import { useRadar } from "../lib/useRadar";
import { AskPanelContext } from "../lib/useAskChat";
import { useRuns } from "../lib/hubData";
import { WORKSPACES } from "../lib/processes";
import { cardView } from "../lib/workspaceCard";
import { useActivity, useHouseFlow } from "./ProcessHub";
import type { RadarTheme, Taxonomy } from "../types";

const NONE: RadarTheme[] = [];

const THEME_LAB_TABS: [string, string][] = [
  ["#/rdLab", "Themes & Radar"],
  ["#/rdLab/research", "Research"],
  ["#/emergingThemes", "Radar scan"],
  ["#/taxonomy/catalog", "Taxonomy Library"],
  ["#/taxonomy/authority", "Authority Taxonomy"],
  ["#/themes", "Theme dossiers"],
  ["#/designStrategy", "Thematic Universe"],
  ["#/drivers", "Drivers"],
];

/** `#/rdLab` (spec research-workbench, slice 6): one dense page of the themes and the candidates. A row opens its
 * details in the panel. The head's `New theme` is the one way to start a theme; promoting a candidate and copying a theme are
 * start options inside that flow. */
export function ThemeLab({ canAsk }: { canAsk: boolean }) {
  const ask = useContext(AskPanelContext);
  const showPanel = useContext(PanelShowContext);
  const [query, setQuery] = useState("");
  // The head's drawing lights up as before: a run going or a decision waiting in Theme Lab.
  const { runs } = useRuns();
  const { flow } = useHouseFlow();
  const activity = useActivity();
  const tone = cardView(WORKSPACES.find((w) => w.id === "rdLab")!, runs, flow, new Date(), activity).status.tone;
  const select = (kind: "theme" | "candidate", id: string) => { window.location.hash = labHref(kind, id); };
  const taxonomies = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[] });
  const radar = useRadar();
  const selected = labSelection(useLocation().search);
  // A pick in the list pane only changes the address: the panel opens for it too, as it does for a row click.
  const showRef = useRef(showPanel);
  showRef.current = showPanel;
  const selectedKey = selected ? `${selected.kind}:${selected.id}` : null;
  useEffect(() => { if (selectedKey) showRef.current(); }, [selectedKey]);
  const allThemes = latestThemes(taxonomies.data ?? []);
  const radarThemes = radar.data?.themes ?? NONE;
  const allCandidates = flaggedFirst(radarThemes);
  const q = query.trim().toLowerCase();
  const themes = q ? allThemes.filter((t) => t.name.toLowerCase().includes(q) || t.status.toLowerCase().includes(q)) : allThemes;
  const candidates = q ? allCandidates.filter((c) => c.label.toLowerCase().includes(q) || (c.flag ?? "").toLowerCase().includes(q)) : allCandidates;
  const theme = selected?.kind === "theme" ? allThemes.find((t) => t.taxonomy_id === selected.id) : undefined;
  const candidate = selected?.kind === "candidate" ? radarThemes.find((t) => t.radar_id === selected.id) : undefined;

  const panel = useMemo<PanelSelection | null>(() => {
    if (theme) return { title: theme.name, detail: `v${theme.version} · ${theme.status}`, tabs: {}, panes: [{ id: "theme", label: "Theme", content: <ThemeDetail theme={theme} signal={signalOf(theme.name, radarThemes)} /> }] };
    if (candidate) return { title: candidate.label, detail: flagLine(candidate), tabs: {}, panes: [{ id: "theme", label: "Theme", content: <CandidateDetail theme={candidate} /> }] };
    return null;
  }, [theme, candidate, radarThemes]);
  useContextSelection(panel);

  const ratifiedCount = allThemes.filter((t) => t.status === "ratified").length;
  const flaggedCount = allCandidates.filter((c) => Boolean(c.flag)).length;

  return (
    <div className="page wb-page tl-page">
      <WorkspaceHead id="rdLab" accent={tone === "wait" || tone === "now" ? tone : null}>
        <button type="button" className="wsp-btn" onClick={() => { window.location.hash = "#/rdLab/new"; }}>New theme</button>
        {canAsk && <button type="button" className="wsp-btn wsp-ghost" onClick={ask.show}>Ask about Theme Lab</button>}
      </WorkspaceHead>

      <p className="mono muted">
        {allThemes.length} themes · {ratifiedCount} ratified · {allCandidates.length} candidates · {flaggedCount} flagged
      </p>

      <nav className="co-tabs" aria-label="Theme Lab views">
        {THEME_LAB_TABS.map(([href, text]) => (
          <a key={href} href={href} aria-selected={href === "#/rdLab" ? "true" : "false"}>{text}</a>
        ))}
      </nav>

      <input
        type="search"
        className="wb-search"
        aria-label="Filter themes and candidates"
        placeholder="Filter themes or radar candidates…"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />

      <section aria-labelledby="tl-themes">
        <h2 id="tl-themes">Themes <span className="muted">{themes.length}</span></h2>
        {taxonomies.isError && <p className="error-text" role="alert">The themes could not be loaded: {errorDetail(taxonomies.error)}</p>}
        <table className="tl-table" aria-label="Themes">
          <thead><tr><th>Theme</th><th>Version</th><th>Status</th><th>Activities</th></tr></thead>
          <tbody>
            {themes.map((t) => (
              <tr key={t.taxonomy_id} data-selected={theme?.taxonomy_id === t.taxonomy_id || undefined} className="clickable-row" {...activatable(() => select("theme", t.taxonomy_id))}>
                <td>{t.name}</td>
                <td className="mono">v{t.version}</td>
                <td>{t.status === "ratified" && t.ratified_by ? `ratified by ${t.ratified_by}` : t.status}</td>
                <td className="mono">{t.theme.activities.length}</td>
              </tr>
            ))}
            {themes.length === 0 && <tr><td colSpan={4} className="muted">{taxonomies.isPending ? "Loading the themes…" : q ? "No themes match." : "No themes yet. Start one with New theme."}</td></tr>}
          </tbody>
        </table>
      </section>

      <section aria-labelledby="tl-candidates">
        <h2 id="tl-candidates">Candidates <span className="muted">{candidates.length}</span></h2>
        {radar.isError && <p className="error-text" role="alert">The radar could not be loaded: {errorDetail(radar.error)}</p>}
        <table className="tl-table" aria-label="Candidates">
          <thead><tr><th>Candidate</th><th>Flag</th><th>Burst</th><th>Companies</th><th>Status</th></tr></thead>
          <tbody>
            {candidates.map((t) => (
              <tr key={t.radar_id} data-selected={candidate?.radar_id === t.radar_id || undefined} className="clickable-row" {...activatable(() => select("candidate", t.radar_id))}>
                <td>{t.label}</td>
                <td>{flagLabel(t.flag)}</td>
                <td className="mono">{one(t.burst)}</td>
                <td className="mono">{t.company_count}</td>
                <td className="muted">{statusLabel(t.status)}</td>
              </tr>
            ))}
            {candidates.length === 0 && <tr><td colSpan={5} className="muted">{radar.isPending ? "Loading the radar…" : q ? "No candidates match." : "No candidates yet. Run a scan on Theme Radar."}</td></tr>}
          </tbody>
        </table>
      </section>

      <details className="tl-disclosure">
        <summary>Portfolio concentration (deduplicated)</summary>
        <ThemeConcentrationPanel />
      </details>
    </div>
  );
}

function ThemeDetail({ theme, signal }: { theme: Taxonomy; signal: RadarTheme | undefined }) {
  return (
    <div className="tl-detail">
      <SignalChart theme={signal} label={theme.name} />
      <p>{theme.theme.description || "No description."}</p>
      <dl>
        <dt>Version</dt><dd>v{theme.version} · {theme.status}</dd>
        <dt>Activities</dt><dd>{theme.theme.activities.length}</dd>
        <dt>Method</dt><dd>{theme.derivation_method.replace(/_/g, " ")}</dd>
      </dl>
      <p><a href={`#/taxonomy/theme/${encodeURIComponent(theme.taxonomy_id)}/activities`}>Open the theme</a></p>
    </div>
  );
}

function CandidateDetail({ theme }: { theme: RadarTheme }) {
  return (
    <div className="tl-detail">
      <SignalChart theme={theme} label={theme.label} />
      <p>{flagLine(theme)}</p>
      {theme.labels.length > 0 && <p className="muted">{theme.labels.join(" · ")}</p>}
      <p><a href={`#/emergingThemes/${encodeURIComponent(theme.radar_id)}`}>Open in Theme Radar</a></p>
    </div>
  );
}
