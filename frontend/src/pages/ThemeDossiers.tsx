import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { STATE_CLASS, STATE_LABEL, dossierHref, shelvedBanner, stepLinkText, stepSegments, visibleDossiers } from "../lib/dossiers";
import type { Dossier, DossierItem, Taxonomy } from "../types";
import { ContextBriefBody } from "../components/ContextBrief";
import { RdLabHead } from "../components/RdLabHead";
import { NO_BRIEF } from "../lib/contextBrief";
import { ThemeResearch } from "./ThemeResearch";
import { SignalChart } from "../components/workbench/SignalChart";
import { signalOf } from "../lib/themeLab";
import { useRadar } from "../lib/useRadar";
import { GraphPanel } from "./TaxonomyStepper";
import { useThemeGraph } from "../lib/useThemeGraph";
import "../styles/rdLabThemes.css";
import "../styles/themeLab.css";

type Props = { params: string[]; onFindCompanies: (taxonomyId: string) => void; onAsk?: (question: string) => void };

/** #/themes lists the theme dossiers; #/themes/<id> shows one dossier's four steps; #/themes/<id>/research its step 3. */
export function ThemeDossiers({ params, onFindCompanies, onAsk }: Props) {
  if (params[0] && params[1] === "research") return <ThemeResearch key={params[0]} id={params[0]} />;
  return params[0] ? <DossierPage key={params[0]} id={params[0]} onFindCompanies={onFindCompanies} /> : <DossierList onAsk={onAsk} />;
}

function useTaxonomies(): Taxonomy[] {
  const [taxonomies, setTaxonomies] = useState<Taxonomy[]>([]);
  useEffect(() => {
    api.listTaxonomies().then((r) => setTaxonomies(r.taxonomies as Taxonomy[]), () => setTaxonomies([]));
  }, []);
  return taxonomies;
}

function TaxonomySelect({ id, value, onChange, taxonomies, optional }: { id: string; value: string; onChange: (v: string) => void; taxonomies: Taxonomy[]; optional?: boolean }) {
  return (
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{optional ? "No taxonomy yet" : "Pick a taxonomy"}</option>
      {taxonomies.map((t) => (
        <option key={t.taxonomy_id} value={t.taxonomy_id}>
          {t.name} ({t.taxonomy_id})
        </option>
      ))}
    </select>
  );
}

/** The Themes page's Ask banner (spec rd-lab-target-state D4): one line and one box; Enter sends the text to the Agent screen. */
function AskBanner({ onAsk }: { onAsk: (question: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form
      className="themes-ask"
      onSubmit={(e) => {
        e.preventDefault();
        const q = text.trim();
        if (q) onAsk(q);
      }}
    >
      <span className="ask-panel-dot" aria-hidden="true" />
      <p>Ask ARP about your themes</p>
      <input type="text" aria-label="Ask about Themes" placeholder="Ask about Themes" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" enterKeyHint="send" />
    </form>
  );
}

/** The two Themes list cells of one dossier: its step bar and who it waits on. Loaded per row; a failed load leaves them empty. */
function StepCells({ id }: { id: string }) {
  const [dossier, setDossier] = useState<Dossier | null>(null);
  useEffect(() => {
    api.getDossier(id).then(setDossier, () => setDossier(null));
  }, [id]);
  if (!dossier) return <><td data-label="Steps" /><td data-label="Waiting on" /></>;
  const { segments, current, waitingOn } = stepSegments(dossier.steps);
  return (
    <>
      <td data-label="Steps">
        <span className="step-bar">
          {segments.map((state, i) => (
            <span key={dossier.steps[i].number} className="step-seg" data-state={state} role="img" aria-label={`${dossier.steps[i].title}: ${state}`} />
          ))}
        </span>
        <span className="muted step-current">{current}</span>
      </td>
      <td data-label="Waiting on">{waitingOn}</td>
    </>
  );
}

function DossierList({ onAsk }: { onAsk?: (question: string) => void }) {
  const [items, setItems] = useState<DossierItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showShelved, setShowShelved] = useState(false);
  const [name, setName] = useState("");
  const [taxonomyId, setTaxonomyId] = useState("");
  const [busy, setBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const taxonomies = useTaxonomies();

  useEffect(() => {
    api.listDossiers().then((r) => setItems(r.items), (err: Error) => setError(err.message));
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setCreateError(null);
    try {
      window.location.hash = dossierHref((await api.createDossier(name, taxonomyId || null)).dossier_id);
    } catch (err) {
      setCreateError((err as Error).message);
      setBusy(false);
    }
  }

  const shown = visibleDossiers(items ?? [], showShelved);
  return (
    <div className="page scr-page rdl-themes">
      <RdLabHead title="Theme dossiers" purpose="One record per theme: where it stands in the four research steps and what waits on someone." />
      {onAsk && <AskBanner onAsk={onAsk} />}
      <form className="card" onSubmit={create} aria-label="New theme">
        <h2>New theme</h2>
        <div className="inline-fields">
          <label htmlFor="dossier-name">Name</label>
          <input id="dossier-name" value={name} onChange={(e) => setName(e.target.value)} required />
          <label htmlFor="dossier-taxonomy">Taxonomy</label>
          <TaxonomySelect id="dossier-taxonomy" value={taxonomyId} onChange={setTaxonomyId} taxonomies={taxonomies} optional />
          <button type="submit" disabled={busy || !name.trim()}>
            Create
          </button>
        </div>
      </form>
      {createError && <p className="error-text" role="alert">The dossier could not be created: {createError}.</p>}
      {error && <p className="error-text" role="alert">Dossiers could not be loaded: {error}.</p>}
      <label>
        <input type="checkbox" checked={showShelved} onChange={(e) => setShowShelved(e.target.checked)} /> Show shelved
      </label>
      <div className="table-wrap">
        <table className="data-table stack-on-phone" aria-label="Theme dossiers">
          <thead>
            <tr>
              <th>Theme</th>
              <th>Origin</th>
              <th>Current step</th>
              <th>Steps</th>
              <th>Waiting on</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {items !== null && shown.length === 0 && (
              <tr>
                <td colSpan={6} className="muted">
                  {items.length ? "Every dossier is shelved. Turn on Show shelved to see them." : "No dossiers yet. Create one above, or promote an Emerging Themes candidate."}
                </td>
              </tr>
            )}
            {shown.map((d) => (
              <tr key={d.dossier_id}>
                <td>
                  <a href={dossierHref(d.dossier_id)}>{d.name}</a>
                  {d.status === "shelved" && <span className="muted"> · shelved</span>}
                </td>
                <td data-label="Origin">{d.origin === "candidate" ? "Emerging Themes" : "Topic"}</td>
                <td className="mono" data-label="Current step">{d.current_step ?? "—"}</td>
                <StepCells id={d.dossier_id} />
                <td className="mono" data-label="Created">{d.created_at.slice(0, 10)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function DossierPage({ id, onFindCompanies }: { id: string; onFindCompanies: (taxonomyId: string) => void }) {
  const [dossier, setDossier] = useState<Dossier | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [chosen, setChosen] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [showBrief, setShowBrief] = useState(false);
  // Shelve and Un-shelve each unmount the control that was used: focus moves to what replaced it.
  // A counter, not a flag, so every repeat of the cycle moves focus again.
  const [moved, setMoved] = useState<{ to: "active" | "shelved"; n: number } | null>(null);
  const reactivatedRef = useRef<HTMLParagraphElement>(null);
  const bannerRef = useRef<HTMLSpanElement>(null);
  const taxonomies = useTaxonomies();
  const radar = useRadar();

  useEffect(() => {
    if (moved) (moved.to === "active" ? reactivatedRef : bannerRef).current?.focus();
  }, [moved]);
  const focusAfter = (to: "active" | "shelved") => setMoved((m) => ({ to, n: (m?.n ?? 0) + 1 }));

  useEffect(() => {
    api.getDossier(id).then(setDossier, (err: Error) => setError(err.message));
  }, [id]);

  const patch = useCallback(
    async (body: Parameters<typeof api.patchDossier>[1]) => {
      setBusy(true);
      setActionError(null);
      try {
        setDossier(await api.patchDossier(id, body));
        return true;
      } catch (err) {
        setActionError((err as Error).message);
        return false;
      } finally {
        setBusy(false);
      }
    },
    [id],
  );

  if (error) return <div className="page scr-page rdl-dossier"><p className="error-text" role="alert">The dossier could not be loaded: {error}.</p><a href="#/themes">All theme dossiers</a></div>;
  if (!dossier) return <p className="muted" role="status">Loading…</p>;
  const banner = shelvedBanner(dossier);
  const step = (n: number) => dossier.steps.find((s) => s.number === n);
  const [spot, define, research, match] = [step(1), step(2), step(3), step(4)];
  const radarTheme = (radar.data?.themes ?? []).find((t) => t.candidate && t.candidate.run_id === dossier.run_id && t.candidate.theme_id === dossier.theme_id) ?? signalOf(dossier.name, radar.data?.themes ?? []);
  return (
    <div className="page scr-page rdl-dossier tl-page">
      <p><a href="#/themes">All theme dossiers</a></p>
      <h1>{dossier.name}</h1>
      <p className="muted meta">
        {dossier.origin === "candidate" ? "Promoted from Emerging Themes" : "Started from a topic"} · <span className="mono">{dossier.dossier_id}</span>
      </p>
      {banner && (
        <div className="banner banner-warning">
          <span role="status" tabIndex={-1} ref={bannerRef} className="focus-target">{banner}</span>{" "}
          {/* aria-disabled, not disabled: a disabled button loses the keyboard's focus, and an Un-shelve that fails never gets it back */}
          <button
            type="button"
            className="secondary"
            aria-disabled={busy}
            onClick={async () => {
              if (!busy && (await patch({ status: "active" }))) focusAfter("active");
            }}
          >
            Un-shelve
          </button>
        </div>
      )}
      {moved?.to === "active" && dossier.status === "active" && (
        <p className="status-text focus-target" role="status" tabIndex={-1} ref={reactivatedRef}>
          Dossier is active again.
        </p>
      )}
      {actionError && <p className="error-text" role="alert">{actionError}</p>}

      <section aria-labelledby="th-thesis">
        <h2 id="th-thesis">Thesis</h2>
        <p>{spot ? <><span className={STATE_CLASS[spot.state]}>{STATE_LABEL[spot.state]}</span> <span className="mono">{spot.detail}</span></> : "—"}</p>
        {spot?.href && <p><a href={spot.href}>{stepLinkText(1, spot.href)}</a></p>}
        {dossier.origin === "candidate" &&
          (!dossier.context_brief ? (
            <p className="muted">{NO_BRIEF}</p>
          ) : showBrief ? (
            <ContextBriefBody brief={dossier.context_brief} />
          ) : (
            <button type="button" className="secondary" onClick={() => setShowBrief(true)}>
              Show context brief
            </button>
          ))}
      </section>

      <section aria-labelledby="th-definition">
        <h2 id="th-definition">Definition</h2>
        {dossier.taxonomy_id ? <DefinitionOf taxonomyId={dossier.taxonomy_id} state={define} /> : <p>—</p>}
        {!dossier.taxonomy_id && (
          <form
            className="inline-fields"
            onSubmit={(e) => {
              e.preventDefault();
              if (chosen) patch({ taxonomy_id: chosen });
            }}
          >
            <label htmlFor="dossier-choose">Choose a taxonomy</label>
            <TaxonomySelect id="dossier-choose" value={chosen} onChange={setChosen} taxonomies={taxonomies} />
            <button type="submit" disabled={busy || !chosen}>
              Choose a taxonomy
            </button>
          </form>
        )}
      </section>

      <section aria-labelledby="th-universe">
        <h2 id="th-universe">Universe</h2>
        <p>{match ? <><span className={STATE_CLASS[match.state]}>{STATE_LABEL[match.state]}</span> <span className="mono">{match.detail}</span></> : "—"}</p>
        {match?.href &&
          (match.href === "#/theme" && dossier.taxonomy_id ? (
            <a href="#/rdLab/match" onClick={(e) => { e.preventDefault(); onFindCompanies(dossier.taxonomy_id!); }}>
              {stepLinkText(4, match.href)}
            </a>
          ) : (
            <a href={match.href}>{stepLinkText(4, match.href)}</a>
          ))}
      </section>

      <section aria-labelledby="th-chain">
        <h2 id="th-chain">Value chain</h2>
        {dossier.taxonomy_id ? <ValueChainOf taxonomyId={dossier.taxonomy_id} /> : <p>—</p>}
      </section>

      <section aria-labelledby="th-signals">
        <h2 id="th-signals">Signals</h2>
        <SignalChart theme={radarTheme} label={dossier.name} />
        {radarTheme ? <p><a href={`#/emergingThemes/${encodeURIComponent(radarTheme.radar_id)}`}>Open in Theme Radar</a></p> : <p className="muted">No scans of this theme yet.</p>}
      </section>

      <section aria-labelledby="th-notes">
        <h2 id="th-notes">Notes</h2>
        <p>{research ? <><span className={STATE_CLASS[research.state]}>{STATE_LABEL[research.state]}</span> <span className="mono">{research.detail}</span></> : "—"}</p>
        {research?.href && <p><a href={research.href}>{stepLinkText(3, research.href)}</a></p>}
        {dossier.status === "active" && (
          <form
            className="inline-fields"
            aria-label="Shelve"
            onSubmit={async (e) => {
              e.preventDefault();
              if (busy || !reason.trim()) return;
              if (await patch({ status: "shelved", reason })) {
                setReason("");
                focusAfter("shelved");
              }
            }}
          >
            <label htmlFor="dossier-reason">Reason</label>
            <input id="dossier-reason" value={reason} onChange={(e) => setReason(e.target.value)} required />
            <button type="submit" className="secondary" aria-disabled={busy || !reason.trim()}>
              Shelve
            </button>
          </form>
        )}
      </section>
    </div>
  );
}

/** The latest version of the taxonomy a dossier names: its name, version and activities; "—" until it loads or when it cannot be read. */
function useLatestVersion(taxonomyId: string): Taxonomy | null {
  const versions = useQuery({ queryKey: ["taxonomy-versions", taxonomyId], queryFn: () => api.listTaxonomyVersions(taxonomyId), retry: false });
  const list = versions.data?.versions ?? [];
  return list.length ? list.reduce((a, b) => (b.version > a.version ? b : a)) : null;
}

function DefinitionOf({ taxonomyId, state }: { taxonomyId: string; state: Dossier["steps"][number] | undefined }) {
  const latest = useLatestVersion(taxonomyId);
  if (!latest) return <p>—</p>;
  return (
    <>
      <p>
        <a href={`#/taxonomy/theme/${encodeURIComponent(taxonomyId)}`}>{latest.name}</a> <span className="mono">v{latest.version} · {latest.status}</span>
        {state && <> <span className={STATE_CLASS[state.state]}>{STATE_LABEL[state.state]}</span></>}
      </p>
      <p>{latest.theme.description || "No description."}</p>
      <ul className="plain-list">{latest.theme.activities.map((a) => <li key={a.activity_id}>{a.name}</li>)}</ul>
    </>
  );
}

function ValueChainOf({ taxonomyId }: { taxonomyId: string }) {
  const latest = useLatestVersion(taxonomyId);
  return latest ? <GraphOf latest={latest} /> : <p>—</p>;
}

function GraphOf({ latest }: { latest: Taxonomy }) {
  return <GraphPanel latest={latest} graph={useThemeGraph(latest.taxonomy_id, latest.version)} />;
}
