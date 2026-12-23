import "../styles/themeLab.css";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ThemeSetup } from "../components/workbench/ThemeSetup";
import { RdLabHead } from "../components/RdLabHead";
import { UniversePicker } from "../components/UniversePicker";
import { SetupButton } from "../components/workbench/SetupButton";
import { useContextSelection, type PanelSelection } from "../lib/contextPanel";
import { CREATABLE_METHODS, METHOD_LABELS } from "../lib/derivationMethods";
import { flowHref } from "../lib/themeFlow";
import { latestThemes } from "../lib/themeLab";
import { useThemeSetup } from "../lib/themeSetup";
import { errorDetail } from "../lib/themeLayers";
import { useRadar } from "../lib/useRadar";
import type { DerivationMethod, Taxonomy } from "../types";

type Start = "new" | "promote" | "copy";
const OPTIONS: [Start, string][] = [["new", "New"], ["promote", "Promote candidate"], ["copy", "Copy existing"]];

function initialQueryPrefill(): { candidate: string; name: string } {
  const qIndex = window.location.hash.indexOf("?");
  const params = new URLSearchParams(qIndex >= 0 ? window.location.hash.slice(qIndex + 1) : window.location.search);
  return {
    candidate: params.get("candidate") ?? "",
    name: params.get("name") ?? "",
  };
}

/** `#/rdLab/new` (spec research-workbench, slice 6): the first step of New theme, Describe. Name and description, and how to start: a new
 * draft, a promoted Theme Radar candidate or a copy of an existing theme. The draft opens at its activities. */
export function ThemeNew({ initialCandidate, initialName }: { initialCandidate?: string; initialName?: string } = {}) {
  const prefill = initialQueryPrefill();
  const seedCandidate = initialCandidate ?? prefill.candidate;
  const seedName = initialName ?? prefill.name;
  const [start, setStart] = useState<Start>(seedCandidate ? "promote" : "new");
  const [name, setName] = useState(seedName);
  const [description, setDescription] = useState("");
  const [candidateKey, setCandidateKey] = useState(seedCandidate);
  const [reason, setReason] = useState("");
  const [copyId, setCopyId] = useState("");
  const [method, setMethod] = useState<DerivationMethod>("llm_draft");
  const [useSampleIo, setUseSampleIo] = useState(false);
  const [mineNews, setMineNews] = useState(true);
  const [universePath, setUniversePath] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const setup = useThemeSetup(null);
  const radar = useRadar();
  const taxonomies = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[] });
  const themes = latestThemes(taxonomies.data ?? []);
  const open = (radar.data?.themes ?? []).filter((t) => t.candidate && (t.status === "candidate" || t.status === "under_review"));
  const picked = open.find((t) => `${t.candidate!.run_id}/${t.candidate!.theme_id}` === candidateKey);
  const copied = themes.find((t) => t.taxonomy_id === copyId);

  const panel = useMemo<PanelSelection>(() => ({ title: "New theme", detail: "Setup", tabs: {}, panes: [{ id: "setup", label: "Setup", content: <ThemeSetup values={setup.values} onChange={setup.change} /> }] }), [setup.values, setup.change]);
  useContextSelection(panel);

  const ready = busy ? false : start === "new" ? !!name.trim() : start === "promote" ? !!picked && !!reason.trim() : !!copied && !!name.trim();

  async function create() {
    setBusy(true);
    setError(null);
    try {
      let id: string;
      if (start === "promote") {
        const done = await api.promoteEmergingThemeCandidate(picked!.candidate!.run_id, picked!.candidate!.theme_id, reason.trim(), null);
        if (!done.promoted_to_taxonomy_id) throw new Error("The candidate was promoted, but no theme draft came back.");
        id = done.promoted_to_taxonomy_id;
      } else {
        const body = start === "copy"
          ? { name, description, derivation_method: "manual", theme: { ...copied!.theme, name, description }, source_notes: `Copied from ${copied!.name} v${copied!.version}.` }
          : {
              name,
              description,
              derivation_method: method,
              use_sample_io: method === "industry_anchored" && useSampleIo,
              authority_urls: [], // still sent, empty: the create request keeps its shape
              universe_path: method === "news_transcript_mining" ? universePath : null,
              mine_news: method === "news_transcript_mining" ? mineNews : setup.values.sources.includes("News"),
            };
        id = ((await api.createTaxonomy(body)) as Taxonomy).taxonomy_id;
      }
      setup.keepAs(id);
      window.location.hash = flowHref(id, "activities");
    } catch (err) {
      setError(errorDetail(err));
      setBusy(false);
    }
  }

  return (
    <div className="page scr-page tl-page">
      <RdLabHead title="New theme" purpose="Describe the theme, then draft its activities and value chain." actions={<SetupButton />} />
      <form className="tl-flow" onSubmit={(e) => { e.preventDefault(); if (ready) void create(); }}>
        <fieldset className="tl-options">
          <legend>Start from</legend>
          {OPTIONS.map(([value, label]) => (
            <label key={value}>
              <input type="radio" name="start" value={value} checked={start === value} onChange={() => setStart(value)} />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>

        {start === "promote" ? (
          <>
            <label className="field-label">
              Candidate
              <select value={candidateKey} onChange={(e) => setCandidateKey(e.target.value)}>
                <option value="">{radar.isPending ? "Loading…" : open.length ? "Choose a candidate" : "No candidate waits for a decision"}</option>
                {open.map((t) => <option key={t.radar_id} value={`${t.candidate!.run_id}/${t.candidate!.theme_id}`}>{t.label}</option>)}
              </select>
            </label>
            <label className="field-label">
              Reason
              <input value={reason} onChange={(e) => setReason(e.target.value)} />
            </label>
          </>
        ) : (
          <>
            {start === "copy" && (
              <label className="field-label">
                Theme to copy
                <select value={copyId} onChange={(e) => { setCopyId(e.target.value); const t = themes.find((x) => x.taxonomy_id === e.target.value); if (t && !name) { setName(`${t.name} copy`); setDescription(t.theme.description); } }}>
                  <option value="">{taxonomies.isPending ? "Loading…" : "Choose a theme"}</option>
                  {themes.map((t) => <option key={t.taxonomy_id} value={t.taxonomy_id}>{t.name} (v{t.version})</option>)}
                </select>
              </label>
            )}
            {start === "new" && (
              <label className="field-label">
                Derivation method
                <select value={method} onChange={(e) => setMethod(e.target.value as DerivationMethod)}>
                  {CREATABLE_METHODS.map((m) => <option key={m} value={m}>{METHOD_LABELS[m]}</option>)}
                </select>
              </label>
            )}
            <label className="field-label">
              Theme name
              <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
            </label>
            <label className="field-label">
              Description
              <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
            </label>
            {start === "new" && method === "industry_anchored" && (
              <label className="checkbox-label">
                <input type="checkbox" checked={useSampleIo} onChange={(e) => setUseSampleIo(e.target.checked)} />
                Anchor against the bundled sample input-output industry list
              </label>
            )}
            {start === "new" && method === "news_transcript_mining" && (
              <>
                <UniversePicker onResolved={(path) => setUniversePath(path)} />
                <label className="checkbox-label">
                  <input type="checkbox" checked={mineNews} onChange={(e) => setMineNews(e.target.checked)} />
                  Also search news for activity mentions (in addition to any selected company universe)
                </label>
              </>
            )}
          </>
        )}
        <div className="toolbar">
          <button type="submit" disabled={!ready} aria-busy={busy}>{start === "promote" ? "Promote and draft" : "Draft theme"}</button>
          <a href="#/rdLab">Cancel</a>
        </div>
        {error && <p className="error-text" role="alert">{error}</p>}
      </form>
    </div>
  );
}
