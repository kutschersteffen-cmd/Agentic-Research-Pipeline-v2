import { useRef, useState } from "react";
import { Toast, type Said } from "../../components/ui/Toast";
import { Icon } from "../../components/Icon";
import { HoldButton } from "../../components/ui/HoldButton";
import { errorDetail } from "../../lib/themeLayers";
import { useThemeGraph } from "../../lib/useThemeGraph";
import { companiesHref, graphHref, type MachineAddress } from "../theme-builder/address";
import { BoxPanel } from "../theme-builder/BoxPanel";
import { Activities, DescribeTheme, SourceTable, activitiesOf } from "../theme-builder/DescribeTheme";
import { GraphDrawing } from "../theme-builder/GraphDrawing";
import { GraphStep, GraphWithPanel } from "../theme-builder/GraphStep";
import { Failure, ListWindow, Note, ReasonPanel, Section, StatusPill, StepPage, usePick, useRights } from "../theme-builder/parts";
import { aboutOf, act, approve, decideBox, refOf, sendBack, useThemeAction, useThemes, type PlainAction, type ThemeState } from "../theme-builder/themeApi";
import { ProfileWindow } from "./profile-window/ProfileWindow";
import { profileLine, useThemeProfile } from "./profile-window/profileApi";
import { SchemaWindow } from "./SchemaWindow";
import { lastError } from "../../lib/storing";

const TITLE = "Theme Machine";
const QUESTION = "How does it all fit together?";

type Panel = { kind: "box" | "reject"; id: string } | { kind: "sendBack" };

/** Page 1 of a theme: what it is about, its sources, its graph with the check of every box, and its versions; then a second person approves it.
 * The ways into a graph, a theme without a graph and a graph that is being built are the form and the pages of Theme Graph as they were. */
export function MachinePage({ address, theme }: { address: MachineAddress; theme: ThemeState | null }) {
  if (address.from || !theme || theme.boxes === 0 || theme.build.state === "running") return <GraphStep address={address} theme={theme} />;
  return <Machine theme={theme} />;
}

function introOf(theme: ThemeState, mine: boolean, approvesOwn: boolean) {
  if (theme.status === "approved") return "The theme is approved. ARP has built the schema from the graph.";
  if (theme.status === "in_review") return mine ? approvesOwn ? "You submitted this theme. Approve it, or take it back to change it." : "You submitted this theme. A second person has to approve it." : "Another person submitted this theme. Check the graph and what the schema gets, then approve it or send it back.";
  if (theme.boxes_open > 0) return "The graph shows what goes into each activity and what it is used for. Check every box: approve it if it fits, reject it if it does not.";
  if (theme.status === "sent_back") return "The approver sent the theme back. Change it, then submit it again.";
  if (approvesOwn) return "Every box is checked. Submit the theme and approve it, then ARP builds the schema from the graph.";
  return "Every box is checked. Submit the theme: a second person approves it, then ARP builds the schema from the graph.";
}

function Machine({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const graph = useThemeGraph(theme.taxonomy_id, theme.version, theme.submission);
  const { canEdit, mayApprove, approvesOwn, submitted } = useRights();
  const { picked, pick, close } = usePick<Panel>();
  const [editing, setEditing] = useState(false);
  const [window, setWindow] = useState<"schema" | "profile" | null>(null);
  const [said, setSaid] = useState<Said | null>(null);
  const step = useThemeAction((action: PlainAction) => act(ref, action));
  const submission = theme.submission ?? "";
  const accept = useThemeAction(() => approve(ref, "approve", submission));
  const back = useThemeAction((reason: string) => sendBack(ref, "send-back", submission, reason), close);
  // A decision closes the panel of its own box only: the analyst may have opened the next box while it was saved.
  const open = useRef(picked);
  open.current = picked;
  const decide = useThemeAction((d: { id: string; decision: "approve" | "reject" | "reopen"; reason?: string }) => decideBox(ref, d.id, d.decision, d.reason), (_, d) => {
    const now = open.current;
    if (now && "id" in now && now.id === d.id) close();
  });

  const nodes = graph.data?.nodes ?? [];
  const edges = graph.data?.edges ?? [];
  const rejected = nodes.filter((n) => n.status === "rejected");
  const box = picked && "id" in picked ? nodes.find((n) => n.node_id === picked.id) : undefined;
  const mine = submitted(theme.submitted_by);
  const reviewing = theme.status === "in_review";
  const approved = theme.status === "approved";
  const schemaWaits = approved && theme.next_step === "machine"; // only a draft of the schema, nobody approved it yet
  const draftAbove = approved && !schemaWaits && theme.schema?.draft_version != null && theme.schema.approved_version != null; // a newer draft above an approved version
  const editable = canEdit && !reviewing && !approved;
  if (editing) return <DescribeTheme key={theme.build.started_at ?? "draft"} theme={theme} signal={null} onClose={() => setEditing(false)} />;
  return (
    <StepPage title={TITLE} theme={theme} question={approved ? undefined : QUESTION} intro={introOf(theme, mine, approvesOwn)} actions={<>
      <button type="button" className={schemaWaits || draftAbove ? undefined : "secondary"} onClick={() => setWindow("schema")}>{!approved ? "Schema" : schemaWaits || draftAbove ? "Draft Schema" : "Edit Schema"}</button>
      {editable && <button type="button" disabled={theme.boxes_open > 0 || step.isPending} aria-busy={step.isPending} onClick={() => step.mutate("submit")}>Submit theme</button>}
      {reviewing && mine && <button type="button" className="secondary" disabled={step.isPending} aria-busy={step.isPending} onClick={() => step.mutate("take-back")}>Take back</button>}
      {reviewing && mayApprove(theme.submitted_by) && <>
        {!mine && <button type="button" className="secondary" onClick={() => pick({ kind: "sendBack" })}>Send back</button>}
        <HoldButton disabled={accept.isPending || !graph.data || graph.isPlaceholderData} aria-busy={accept.isPending} onHold={() => accept.mutate(undefined)}>Approve theme</HoldButton>
      </>}
      {approved && schemaWaits && <><button type="button" className="secondary" disabled aria-describedby="schema-first">Next: Companies</button><span id="schema-first" className="muted">Approve the schema first.</span></>}
      {approved && !schemaWaits && <a className={draftAbove ? "button-link secondary" : "button-link"} href={companiesHref(ref)}>Next: Companies</a>}
    </>}>
      <Failure of={graph.error ?? lastError(step, accept)} />
      {draftAbove && <Note>Runs use version {theme.schema?.approved_version} until you approve this draft.</Note>}
      {theme.build.state === "failed" && <Note tone="bad">No new boxes were proposed: {theme.build.error}</Note>}
      {theme.status === "sent_back" && theme.reason && <Note tone="warn">Reason: “{theme.reason}”</Note>}
      {editable && theme.boxes_open > 0 && <Note>{theme.boxes_open} of {theme.boxes} boxes {theme.boxes_open === 1 ? "is" : "are"} still to check. Click a box to see why ARP proposes it.</Note>}
      {reviewing && mine && !mayApprove(theme.submitted_by) && <Note tone="warn">Waiting for approval. You cannot approve your own theme: another approver signs in and finds it under Overview, marked In review. Until then nothing can be changed.</Note>}
      {rejected.length > 0 && editable && (
        <Note action={<div className="tb-actions">{rejected.map((n) => <button key={n.node_id} type="button" className="secondary" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate({ id: n.node_id, decision: "reopen" })}>Undo {rejected.length > 1 ? n.name : ""}</button>)}</div>}>
          {rejected.map((n) => n.name).join(", ")} {rejected.length > 1 ? "were rejected and are" : "was rejected and is"} no longer in the graph.
        </Note>
      )}
      <Section title="About this theme" actions={editable && <button type="button" className="secondary" onClick={() => setEditing(true)}><Icon name="Edit" />Edit</button>}>
        {aboutOf(theme) && <p>{aboutOf(theme)}</p>}
        <Activities rows={activitiesOf(theme)} />
      </Section>
      <Sources theme={theme} />
      <Section title="Theme Graph">
        {approved || reviewing || !graph.data
          ? <GraphWithPanel of={ref} />
          : <GraphDrawing of={ref} nodes={nodes} edges={edges} picked={box?.node_id} onPick={(n) => pick({ kind: "box", id: n.node_id })} />}
      </Section>
      {approved && !schemaWaits && <ExtractionProfile theme={theme} onOpen={() => setWindow("profile")} />}
      <Versions theme={theme} hasGraph={graph.data != null} />
      {window === "schema" && <SchemaWindow theme={theme} onClose={() => setWindow(null)} onApproved={(text) => setSaid({ text })} onProfile={() => setWindow("profile")} />}
      {window === "profile" && <ProfileWindow theme={theme} onClose={() => setWindow(null)} onSchema={() => setWindow("schema")} />}
      <Toast said={said} onGone={() => setSaid(null)} />
      {box && picked?.kind === "box" && (
        <BoxPanel
          of={ref} node={box} nodes={nodes} edges={edges} onPick={(n) => pick({ kind: "box", id: n.node_id })} onClose={close} error={decide.error}
          actions={editable && <>
            {box.status === "proposed" && <button type="button" disabled={decide.isPending} aria-busy={decide.isPending} onClick={() => decide.mutate({ id: box.node_id, decision: "approve" })}><Icon name="Approve" />Approve</button>}
            <button type="button" className="secondary" disabled={decide.isPending} onClick={() => pick({ kind: "reject", id: box.node_id })}><Icon name="Reject" />Reject</button>
          </>}
        />
      )}
      {box && picked?.kind === "reject" && (
        <ReasonPanel
          title={`Reject ${box.name}`} label="Why does it not fit?" hint="A rejected box leaves the graph. The reason is kept." confirm="Reject box" busy={decide.isPending} error={decide.error}
          onConfirm={(reason) => decide.mutate({ id: box.node_id, decision: "reject", reason })} onClose={() => pick({ kind: "box", id: box.node_id })}
        />
      )}
      {picked?.kind === "sendBack" && <ReasonPanel title="Send back" label="What has to change?" confirm="Send back" busy={back.isPending} error={back.error} onConfirm={(reason) => back.mutate(reason)} onClose={close} />}
    </StepPage>
  );
}

/** The documents a person added, and those the boxes of the graph quote. */
function Sources({ theme }: { theme: ThemeState }) {
  const graph = useThemeGraph(theme.taxonomy_id, theme.version);
  const failed = graph.isError && errorDetail(graph.error) !== "no graph";
  const boxes = new Map<string, { url: string | null; names: Set<string> }>();
  for (const n of graph.data?.nodes ?? []) {
    if (n.kind === "Theme" || n.status === "rejected") continue;
    for (const s of n.sources) {
      const known = boxes.get(s.title) ?? { url: s.url ?? null, names: new Set<string>() };
      boxes.set(s.title, { ...known, names: known.names.add(n.name) });
    }
  }
  return (
    <Section title="Sources">
      {theme.sources.length > 0 && <SourceTable label="Added documents" rows={theme.sources} />}
      {failed && <Failure of={graph.error} />}
      {!failed && boxes.size === 0 && theme.sources.length === 0 && <p className="muted">No sources yet.</p>}
      {boxes.size > 0 && (
        <ListWindow rows={[...boxes]} name={([title, { names }]) => `${title} ${[...names].join(" ")}`} find="Find a source">{(shown) => (
          <table className="tb-table" aria-label="Sources of the graph">
            <thead><tr><th>Quoted in the graph</th><th>For</th></tr></thead>
            <tbody>
              {shown.map(([title, { url, names }]) => (
                <tr key={title}><td>{url ? <a href={url} target="_blank" rel="noreferrer">{title}</a> : title}</td><td>{[...names].join(", ")}</td></tr>
              ))}
            </tbody>
          </table>
        )}</ListWindow>
      )}
    </Section>
  );
}

/** How the values of the schema are read: the profile of the theme in one line, and the window to change it. */
function ExtractionProfile({ theme, onOpen }: { theme: ThemeState; onOpen: () => void }) {
  const profile = useThemeProfile(refOf(theme));
  return (
    <Section title="Extraction Profile" actions={<button type="button" className="secondary" onClick={onOpen}>Extraction Profile</button>}>
      {profile.data ? <p>{profileLine(profile.data)}</p> : profile.error ? <Failure of={profile.error} /> : <p className="muted">Loading…</p>}
    </Section>
  );
}

/** The other versions of the theme, and for an approved one with no newer version the way to start the next. */
function Versions({ theme, hasGraph }: { theme: ThemeState; hasGraph: boolean }) {
  const { canEdit } = useRights();
  const themes = useThemes().data ?? [];
  const others = themes.filter((t) => t.taxonomy_id === theme.taxonomy_id && t.version !== theme.version);
  const newer = others.some((t) => t.version > theme.version);
  const start = theme.status === "approved" && !newer && canEdit;
  return (
    <Section title="Versions" actions={start && <a className="button-link secondary" href={graphHref("version", { theme: refOf(theme) })}>Start version {theme.version + 1}</a>}>
      {others.map((t) => <p key={t.version}><a href={`#/rdLab/machine/${encodeURIComponent(t.taxonomy_id)}/${t.version}`}>Version {t.version}</a> <StatusPill theme={t} /> {t.next_text}</p>)}
      {theme.status === "approved" && !newer && <p className="muted">This theme is approved{hasGraph ? ", so its graph is fixed." : "."} To change it, start version {theme.version + 1}. Version {theme.version} and its results stay as they are.</p>}
      {others.length === 0 && theme.status !== "approved" && <p className="muted">This is version {theme.version}. When it is approved, its graph is fixed and a next version can be started from it.</p>}
      {newer && <p className="muted">Version {Math.max(...others.map((t) => t.version))} has been started. Version {theme.version} and its results stay as they are.</p>}
    </Section>
  );
}
