import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { WORKSPACES } from "../../lib/processes";
import { currentHref, sidebarGroupsFor } from "../../lib/sidebar";
import { describeSteps, FLOW_STEPS, flowStepOf, labHref, labSelection, themeFlowSteps, type FlowStep } from "../../lib/themeFlow";
import { flaggedFirst, latestThemes } from "../../lib/themeLab";
import { taxonomySchemaQuery } from "../../lib/taxonomySchemaQuery";
import { useRadar } from "../../lib/useRadar";
import { useThemeGraph } from "../../lib/useThemeGraph";
import { screenMeta, WORKSPACE_DONE_WHEN } from "../../lib/workbenchGuidance";
import type { Taxonomy } from "../../types";
import { DotStepper } from "./DotStepper";

const RUN_STEPS = ["Setup", "Funnel", "Review"] as const;

/** The route's flow, if it is one: a drafted theme (`#/taxonomy/theme/<id>/<step>`), `#/rdLab/new` or a match run. */
function flowOf(hash: string): { kind: "draft"; id: string; step: FlowStep } | { kind: "describe" } | { kind: "match"; run: string | null; review: boolean } | null {
  const [, tab, a, b, c] = hash.split("/");
  if (tab === "taxonomy" && a === "theme" && b) return { kind: "draft", id: decodeURIComponent(b), step: flowStepOf(c) };
  if (tab === "rdLab" && a === "new") return { kind: "describe" };
  if (tab === "rdLab" && a === "match") return { kind: "match", run: b ? decodeURIComponent(b) : null, review: c === "review" };
  return null;
}

/** Theme Lab's list pane (spec research-workbench, slice 6): the themes and candidates, or, inside New theme or Match companies, the
 * steps of that flow as a vertical dot stepper. */
export function ThemeLabList({ hash, search, onPick }: { hash: string; search: string; onPick: () => void }) {
  const flow = flowOf(hash);
  return (
    <aside className="wb-list" aria-label="Theme Lab" onClick={(e) => (e.target as HTMLElement).closest("a") && onPick()}>
      <div className="wb-list-body">
        <h2>Theme Lab</h2>
        {flow?.kind === "describe" && <DotStepper steps={describeSteps()} />}
        {flow?.kind === "draft" && <DraftSteps id={flow.id} step={flow.step} />}
        {flow?.kind === "match" && <MatchSteps run={flow.run} review={flow.review} />}
        {!flow && <Lists hash={hash} search={search} />}
      </div>
      <div className="wb-done-when">
        <strong>Done when</strong>
        {WORKSPACE_DONE_WHEN.rdLab}
      </div>
    </aside>
  );
}

function DraftSteps({ id, step }: { id: string; step: FlowStep }) {
  const versions = useQuery({ queryKey: ["taxonomy-versions", id], queryFn: () => api.listTaxonomyVersions(id) });
  const list = versions.data?.versions ?? [];
  if (list.length === 0) return <DotStepper steps={FLOW_STEPS.map((s) => ({ label: s.label, state: s.id === step ? "now" : "wait" }))} />;
  return <LoadedSteps id={id} step={step} versions={list} />;
}

function LoadedSteps({ id, step, versions }: { id: string; step: FlowStep; versions: Taxonomy[] }) {
  const latest = versions.reduce((a, b) => (b.version > a.version ? b : a));
  const ratified = versions.filter((v) => v.status === "ratified").reduce<Taxonomy | null>((a, b) => (!a || b.version > a.version ? b : a), null);
  const graph = useThemeGraph(id, latest.version);
  const schema = useQuery(taxonomySchemaQuery(ratified ?? latest));
  return <DotStepper steps={themeFlowSteps(id, step, { versions, graph: graph.data ?? null, schema: !ratified ? undefined : schema.data && { release_flag: !!schema.data.release_flag } })} />;
}

function MatchSteps({ run, review }: { run: string | null; review: boolean }) {
  const now = review ? "Review" : run ? "Funnel" : "Setup";
  const at = RUN_STEPS.indexOf(now);
  const href = (s: (typeof RUN_STEPS)[number]) => (s === "Setup" ? "#/rdLab/match" : run ? `#/rdLab/match/${encodeURIComponent(run)}${s === "Review" ? "/review" : ""}` : undefined);
  return <DotStepper steps={RUN_STEPS.map((s, i) => ({ label: s, href: href(s), state: i === at ? "now" : i < at ? "done" : "wait" }))} />;
}

function Lists({ hash, search }: { hash: string; search: string }) {
  const [themesOpen, setThemesOpen] = useState(true);
  const [candidatesOpen, setCandidatesOpen] = useState(true);
  const taxonomies = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[] });
  const radar = useRadar();
  const selected = labSelection(search);
  const w = WORKSPACES.find((x) => x.id === "rdLab")!;
  const groups = sidebarGroupsFor(w);
  const here = currentHref(hash, groups.flatMap((g) => g.links.map(([href]) => href)));
  const themes = latestThemes(taxonomies.data ?? []);
  const candidates = flaggedFirst(radar.data?.themes ?? []);
  return (
    <>
      {groups.map((g) => (
        <div key={g.title}>
          {g.title !== w.name && g.title !== w.short && <h3>{g.title}</h3>}
          <ul>
            {g.links.map(([href, label]) => {
              const active = here === href;
              const meta = screenMeta(href);
              return (
                <li key={href}>
                  <div className="wb-proc-step" data-active={active ? "true" : undefined}>
                    <span className="wb-proc-dot" data-state={active ? "active" : "idle"} aria-hidden="true" />
                    <div className="wb-proc-main">
                      <a className="wb-proc-link" href={href} aria-current={active ? "page" : undefined}>{label}</a>
                      {meta && <span className="wb-proc-meta">{meta}</span>}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <div className="wb-list-row">
        <h3>Themes</h3>
        <button type="button" className="wb-tree-toggle" aria-label={themesOpen ? "Collapse themes" : "Expand themes"} aria-expanded={themesOpen} onClick={() => setThemesOpen((v) => !v)}>
          {themesOpen ? "▾" : "▸"}
        </button>
      </div>
      {themesOpen && (
        <ul>
          {themes.map((t) => (
            <li key={t.taxonomy_id}>
              <a href={labHref("theme", t.taxonomy_id)} aria-current={selected?.kind === "theme" && selected.id === t.taxonomy_id ? "true" : undefined}>{t.name}</a>
            </li>
          ))}
          {themes.length === 0 && <li className="wb-list-empty">{taxonomies.isPending ? "Loading…" : "No themes yet"}</li>}
        </ul>
      )}
      <div className="wb-list-row">
        <h3>Candidates</h3>
        <button type="button" className="wb-tree-toggle" aria-label={candidatesOpen ? "Collapse candidates" : "Expand candidates"} aria-expanded={candidatesOpen} onClick={() => setCandidatesOpen((v) => !v)}>
          {candidatesOpen ? "▾" : "▸"}
        </button>
      </div>
      {candidatesOpen && (
        <ul>
          {candidates.map((t) => (
            <li key={t.radar_id}>
              <a href={labHref("candidate", t.radar_id)} aria-current={selected?.kind === "candidate" && selected.id === t.radar_id ? "true" : undefined}>{t.label}</a>
            </li>
          ))}
          {candidates.length === 0 && <li className="wb-list-empty">{radar.isPending ? "Loading…" : "No candidates yet"}</li>}
        </ul>
      )}
    </>
  );
}
