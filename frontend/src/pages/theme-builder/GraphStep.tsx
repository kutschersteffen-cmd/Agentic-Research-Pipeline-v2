import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readThemeGraph, useThemeGraph } from "../../lib/useThemeGraph";
import { errorDetail } from "../../lib/themeLayers";
import type { GraphNode } from "../../lib/themeGraphView";
import { useRadar } from "../../lib/useRadar";
import { companiesHref, go, graphHref, machineHref, type MachineAddress, type ThemeRef } from "./address";
import { BoxPanel } from "./BoxPanel";
import { DescribeTheme, DescriptionView } from "./DescribeTheme";
import { GraphDrawing } from "./GraphDrawing";
import { Failure, Field, Loading, Note, Pill, Section, SidePanel, StepPage, isLong, usePick, useRights } from "./parts";
import { aboutOf, extendTheme, refOf, startVersion, useThemeAction, useThemes, type ThemeState } from "./themeApi";
import { Icon } from "../../components/Icon";
import { LoadError } from "../../components/LoadError";

const TITLE = "Theme Machine";

/** The ways into Theme Machine: which graph the theme starts from, the form a graph is built from, and the page of a graph that is being built. */
export function GraphStep({ address, theme }: { address: MachineAddress; theme: ThemeState | null }) {
  const radar = useRadar();
  const signal = radar.data?.themes.find((t) => t.radar_id === address.signal);
  if (address.signal && radar.isPending) return <StepPage title={TITLE}><Loading /></StepPage>; // the form starts with the signal's name
  if (address.from === "new") return <DescribeTheme key={signal?.radar_id ?? "new"} theme={null} signal={signal ?? null} />;
  if (!theme) return <ChooseGraph signal={signal} />;
  if (address.from === "extend") return <ExtendGraph base={theme} signalName={signal?.label} />;
  if (address.from === "version") return <NewVersion base={theme} />;
  if (theme.build.state === "running") return <Building theme={theme} />;
  if (theme.status === "approved") return <Fixed theme={theme} />;
  return <DescribeTheme key={theme.build.started_at ?? "draft"} theme={theme} signal={null} />;
}

export function GraphWithPanel({ of }: { of: ThemeRef }) {
  const graph = useThemeGraph(of.taxonomyId, of.version);
  const { picked, pick, close } = usePick<string>();
  if (graph.isError) return errorDetail(graph.error) === "no graph" ? <p className="muted">This theme has no graph.</p> : <Failure of={graph.error} />;
  if (!graph.data) return <div className="tb-graph-wait"><Loading /></div>; // keeps the height of a graph, so nothing below jumps when it arrives
  const { nodes, edges } = graph.data;
  const box = nodes.find((n) => n.node_id === picked);
  const show = (n: GraphNode) => pick(n.node_id);
  return (
    <>
      <h2 className="visually-hidden">Theme graph</h2>
      <GraphDrawing of={of} nodes={nodes} edges={edges} picked={box?.node_id} onPick={show} />
      {box && <BoxPanel of={of} node={box} nodes={nodes} edges={edges} onPick={show} onClose={close} />}
    </>
  );
}

/** Whether `text` stands in the theme's name, an activity or a box of its graph. */
function useGraphSearch(themes: ThemeState[], text: string) {
  const words = text.trim().toLowerCase();
  const boxes = useQuery({
    queryKey: ["theme-graph", "box-names", ...themes.map((t) => `${t.taxonomy_id}/${t.version}`)],
    enabled: words.length > 1,
    queryFn: async () => {
      const graphs = await Promise.all(themes.filter((t) => t.boxes > 0).map(async (t) => ({ t, graph: await readThemeGraph(t.taxonomy_id, t.version) })));
      return new Map(graphs.map(({ t, graph }) => [t.taxonomy_id, graph.nodes.map((n) => n.name.toLowerCase())]));
    },
  });
  return (t: ThemeState) => !words || [t.name.toLowerCase(), ...t.activities.map((a) => a.toLowerCase()), ...(boxes.data?.get(t.taxonomy_id) ?? [])].some((x) => x.includes(words));
}

function ChooseGraph({ signal }: { signal?: { radar_id: string; label: string } }) {
  const { canEdit } = useRights();
  const themes = useThemes();
  const [text, setText] = useState("");
  const { picked, pick, close } = usePick<ThemeState>();
  // Only an approved graph can be used or extended; the list holds each theme's newest approved version first.
  const approved = (themes.data ?? []).filter((t) => t.status === "approved" && t.boxes > 0);
  const matches = useGraphSearch(approved, text);
  const found = approved.filter(matches);
  return (
    <StepPage title={TITLE} name={signal?.label} question="Which graph do we start from?" intro="Every theme starts from a theme graph. Use one that exists, extend one, or build a new one.">
      {themes.isError && <LoadError what="The themes" error={themes.error} />}
      {approved.length > 0 && <Field label="Find a graph"><input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Name, activity or material" /></Field>}
      {themes.data && approved.length === 0 && <p className="muted">There is no approved graph yet. Build the first one.</p>}
      {approved.length > 0 && found.length === 0 && <p className="muted">No graph has “{text.trim()}”.</p>}
      {found.length > 0 && (
        <div className="tb-table-wrap" data-long={isLong(approved.length)}>
          <table className="tb-table" aria-label="Graphs">
            <thead><tr><th>Graph</th><th className="tb-w-status">Status</th><th className="tb-w-number">Boxes</th><th className="tb-w-actions"><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>
              {found.map((t) => (
                <tr key={`${t.taxonomy_id}/${t.version}`} aria-selected={picked === t}>
                  <td><strong>{t.name}</strong>{t.version > 1 && `, version ${t.version}`}</td>
                  <td><Pill tone="good">Approved</Pill></td>
                  <td className="tb-number">{t.boxes}</td>
                  <td>
                    <div className="tb-actions">
                      <button type="button" className="secondary" onClick={() => pick(t)} aria-label={`Use ${t.name}`}>Use</button>
                      {canEdit && <a className="button-link secondary" href={graphHref("extend", { theme: refOf(t), signal: signal?.radar_id })} aria-label={`Extend ${t.name}`}>Extend</a>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {picked && <GraphWithPanel of={refOf(picked)} />}
      <Section title="Nothing fits?" actions={canEdit && <a className="button-link secondary" href={graphHref("new", { signal: signal?.radar_id })}>Build a new graph</a>}>
        <p className="muted">You describe the theme and ARP proposes the graph.</p>
      </Section>
      {picked && (
        <SidePanel title={`Use ${picked.name}`} onClose={close}>
          <p>This graph is approved and has a schema. You open it in Theme Machine and then choose companies.</p>
          {aboutOf(picked) && <><h3>What is it about?</h3><p>{aboutOf(picked)}</p></>}
          <div className="tb-actions">
            <a className="button-link" href={machineHref(refOf(picked))}>Use this graph</a>
            <button type="button" className="secondary" onClick={close}>Cancel</button>
          </div>
        </SidePanel>
      )}
    </StepPage>
  );
}

function ExtendGraph({ base, signalName = "" }: { base: ThemeState; signalName?: string }) {
  const [name, setName] = useState(signalName);
  const [instruction, setInstruction] = useState("");
  const extend = useThemeAction(() => extendTheme(refOf(base), name.trim(), instruction.trim()), (t) => go(machineHref(refOf(t))));
  return (
    <StepPage
      title={TITLE} name={name || undefined} question="What should the graph add?" intro="You work on a copy. The original graph stays as it is."
      actions={<>
        <a className="button-link secondary" href={graphHref("choose")}><Icon name="Back" />Back</a>
        <button type="button" disabled={!name.trim() || !instruction.trim() || extend.isPending} aria-busy={extend.isPending} onClick={() => extend.mutate(undefined)}>Propose new boxes</button>
      </>}
    >
      <Failure of={extend.error} />
      <div className="tb-fields">
        <Field label="Name of the new theme"><input value={name} onChange={(e) => setName(e.target.value)} placeholder="For example: Electrolyser makers" maxLength={200} /></Field>
        <Field label="Start from"><input value={base.name} readOnly /></Field>
      </div>
      <Field label="What should be added?"><textarea rows={2} value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="For example: the catalyst materials that PEM electrolysers need" maxLength={2000} /></Field>
      <GraphWithPanel of={refOf(base)} />
    </StepPage>
  );
}

function NewVersion({ base }: { base: ThemeState }) {
  const [instruction, setInstruction] = useState("");
  const next = base.version + 1;
  const start = useThemeAction(() => startVersion(refOf(base), instruction.trim()), (t) => go(machineHref(refOf(t))));
  return (
    <StepPage
      title={TITLE} theme={base} question="What should the graph add?" intro={`You work on version ${next}. Version ${base.version} and its results stay as they are.`}
      actions={<>
        <a className="button-link secondary" href={machineHref(refOf(base))}><Icon name="Back" />Back</a>
        <button type="button" disabled={!instruction.trim() || start.isPending} aria-busy={start.isPending} onClick={() => start.mutate(undefined)}>Propose new boxes</button>
      </>}
    >
      <Failure of={start.error} />
      <Field label="What should be added or changed?"><textarea rows={2} value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="For example: add membrane materials" maxLength={2000} /></Field>
      <GraphWithPanel of={refOf(base)} />
    </StepPage>
  );
}

function Building({ theme }: { theme: ThemeState }) {
  const adding = theme.build.instruction !== "";
  return (
    <StepPage
      title={TITLE} theme={theme} actions={<button type="button" disabled>Next: Companies</button>}
      intro={adding ? undefined : "ARP reads your description and sources and proposes the materials, technologies and uses around your activity."}
    >
      <Note tone="run">{adding ? `ARP looks for boxes to add. The ${theme.boxes} approved boxes are kept.` : "Building the graph."} You can leave this page, ARP goes on.</Note>
      <progress className="tb-progress" aria-label="Building the graph" />
      {adding && <GraphWithPanel of={refOf(theme)} />}
    </StepPage>
  );
}

function Fixed({ theme }: { theme: ThemeState }) {
  const { canEdit } = useRights();
  const newer = useThemes().data?.find((t) => t.taxonomy_id === theme.taxonomy_id && t.version > theme.version);
  const hasGraph = useThemeGraph(theme.taxonomy_id, theme.version).data != null;
  return (
    <StepPage title={TITLE} theme={theme} actions={<a className="button-link" href={companiesHref(refOf(theme))}>Next: Companies</a>}>
      {newer
        ? <Note action={<a className="button-link secondary" href={machineHref(refOf(newer))}>Open version {newer.version}</a>}>Version {newer.version} has been started. Version {theme.version} and its results stay as they are.</Note>
        : <Note action={canEdit && <a className="button-link secondary" href={graphHref("version", { theme: refOf(theme) })}>Start version {theme.version + 1}</a>}>
            This theme is approved{hasGraph ? ", so its graph is fixed." : "."} To change it, start version {theme.version + 1}. Version {theme.version} and its results stay as they are.
          </Note>}
      <GraphWithPanel of={refOf(theme)} />
      <DescriptionView theme={theme} />
    </StepPage>
  );
}
