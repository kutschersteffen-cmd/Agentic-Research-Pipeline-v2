import { useState } from "react";
import { useThemeGraph } from "../../lib/useThemeGraph";
import { go, stepHref } from "./address";
import { GraphDrawing } from "./GraphDrawing";
import type { GraphEdge, GraphNode } from "../../lib/themeGraphView";
import { KIND_NAME, linkedTo } from "./graphLayout";
import { Failure, Note, ReasonPanel, SidePanel, StepPage, usePick, useRights } from "./parts";
import { act, approve, decideBox, refOf, sendBack, useThemeAction, type PlainAction, type ThemeState } from "./themeApi";

const QUESTION = "How does it all fit together?";
const HANDED_OVER = [
  ["4 percentages", "Share of revenue, CapEx and OpEx, and R&D intensity"],
  ["12 pieces of evidence", "Revenue, CapEx and R&D amounts, R&D programme, milestone, capacity, orders, partnerships, news, and three stage checks"],
  ["Search words", "From the activity and from the approved boxes of the graph"],
];

type Panel = { kind: "box" | "reject"; id: string } | { kind: "sendBack" };

/** Step 2: every box of the graph is checked, then a second person approves the theme. */
export function ActivitiesStep({ theme }: { theme: ThemeState | null }) {
  if (!theme || theme.boxes === 0 || theme.build.state === "running") {
    return (
      <StepPage title="Activities" theme={theme ?? undefined} question={QUESTION} intro="Here you check the boxes of the graph and approve the theme.">
        <Note action={<a className="button-link" href={stepHref("graph", theme && refOf(theme))}>Go to Theme Graph</a>}>
          {theme?.build.state === "running" ? "The graph is being built." : theme?.status === "approved" ? "This theme was approved without a graph." : "There is no graph yet."}
        </Note>
      </StepPage>
    );
  }
  return <CheckGraph theme={theme} />;
}

function introOf(theme: ThemeState, mine: boolean, approvesOwn: boolean) {
  if (theme.status === "approved") return "The theme is approved. ARP has built the schema from the graph.";
  if (theme.status === "in_review") return mine ? approvesOwn ? "You submitted this theme. Approve it, or take it back to change it." : "You submitted this theme. A second person has to approve it." : "Another person submitted this theme. Check the graph and what the schema gets, then approve it or send it back.";
  if (theme.boxes_open > 0) return "The graph shows what goes into each activity and what it is used for. Check every box: approve it if it fits, reject it if it does not.";
  if (theme.status === "sent_back") return "The approver sent the theme back. Change it, then submit it again.";
  if (approvesOwn) return "Every box is checked. Submit the theme and approve it, then ARP builds the schema from the graph.";
  return "Every box is checked. Submit the theme: a second person approves it, then ARP builds the schema from the graph.";
}

function CheckGraph({ theme }: { theme: ThemeState }) {
  const ref = refOf(theme);
  const graph = useThemeGraph(theme.taxonomy_id, theme.version, theme.submission);
  const { canEdit, mayApprove, approvesOwn, submitted } = useRights();
  const { picked, pick, close } = usePick<Panel>();
  const step = useThemeAction((action: PlainAction) => act(ref, action));
  const submission = theme.submission ?? "";
  const accept = useThemeAction(() => approve(ref, "approve", submission), () => go(stepHref("schema", ref)));
  const back = useThemeAction((reason: string) => sendBack(ref, "send-back", submission, reason), close);
  const decide = useThemeAction((d: { id: string; decision: "approve" | "reject" | "reopen"; reason?: string }) => decideBox(ref, d.id, d.decision, d.reason), close);

  const nodes = graph.data?.nodes ?? [];
  const edges = graph.data?.edges ?? [];
  const rejected = nodes.filter((n) => n.status === "rejected");
  const box = picked && "id" in picked ? nodes.find((n) => n.node_id === picked.id) : undefined;
  const mine = submitted(theme.submitted_by);
  const reviewing = theme.status === "in_review";
  const editable = canEdit && !reviewing && theme.status !== "approved";
  return (
    <StepPage title="Activities" theme={theme} question={QUESTION} intro={introOf(theme, mine, approvesOwn)} actions={<>
      {editable && <a className="button-link secondary" href={stepHref("graph", ref)}>Back</a>}
      {editable && <button type="button" disabled={theme.boxes_open > 0 || step.isPending} onClick={() => step.mutate("submit")}>Submit theme</button>}
      {reviewing && mine && <button type="button" className="secondary" disabled={step.isPending} onClick={() => step.mutate("take-back")}>Take back</button>}
      {reviewing && mayApprove(theme.submitted_by) && <>
        {!mine && <button type="button" className="secondary" onClick={() => pick({ kind: "sendBack" })}>Send back</button>}
        <button type="button" disabled={accept.isPending || !graph.data || graph.isPlaceholderData} onClick={() => accept.mutate(undefined)}>Approve theme</button>
      </>}
      {theme.status === "approved" && <a className="button-link" href={stepHref("schema", ref)}>Next: Schema</a>}
    </>}>
      <Failure of={graph.error ?? step.error ?? accept.error} />
      {theme.build.state === "failed" && <Note tone="bad">No new boxes were proposed: {theme.build.error}</Note>}
      {theme.status === "sent_back" && theme.reason && <Note tone="warn">Reason: “{theme.reason}”</Note>}
      {editable && theme.boxes_open > 0 && <Note>{theme.boxes_open} of {theme.boxes} boxes {theme.boxes_open === 1 ? "is" : "are"} still to check. Click a box to see why ARP proposes it.</Note>}
      {reviewing && mine && !mayApprove(theme.submitted_by) && <Note tone="warn">Waiting for approval. You cannot approve your own theme: another approver signs in and finds it under Themes &amp; Radar, marked In review. Until then nothing can be changed.</Note>}
      {rejected.length > 0 && editable && (
        <Note action={<div className="tb-actions">{rejected.map((n) => <button key={n.node_id} type="button" className="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ id: n.node_id, decision: "reopen" })}>Undo {rejected.length > 1 ? n.name : ""}</button>)}</div>}>
          {rejected.map((n) => n.name).join(", ")} {rejected.length > 1 ? "were rejected and are" : "was rejected and is"} no longer in the graph.
        </Note>
      )}
      {graph.data && <GraphDrawing nodes={nodes} edges={edges} picked={box?.node_id} onPick={(n) => pick({ kind: "box", id: n.node_id })} />}
      {theme.boxes_open === 0 && (
        <div className="tb-table-wrap">
          <table className="tb-table" aria-label="What the schema gets for each activity">
            <thead><tr><th colSpan={2}>What the schema gets for each activity</th></tr></thead>
            <tbody>{HANDED_OVER.map(([what, text]) => <tr key={what}><td className="tb-nowrap"><strong>{what}</strong></td><td>{text}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      {box && picked?.kind === "box" && (
        <BoxPanel
          node={box} nodes={nodes} edges={edges} editable={editable} busy={decide.isPending} error={decide.error} onClose={close}
          onApprove={() => decide.mutate({ id: box.node_id, decision: "approve" })} onReject={() => pick({ kind: "reject", id: box.node_id })}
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

function BoxPanel({ node, nodes, edges, editable, busy, error, onApprove, onReject, onClose }: {
  node: GraphNode; nodes: GraphNode[]; edges: GraphEdge[]; editable: boolean; busy: boolean; error: unknown; onApprove: () => void; onReject: () => void; onClose: () => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const source = node.sources[0];
  const links = linkedTo(node, nodes, edges);
  const quote = source?.quote ?? "";
  const long = quote.length > 400;
  return (
    <SidePanel title={node.name} onClose={onClose}>
      <p>{KIND_NAME[node.kind]}.{links && ` Linked to: ${links}.`}</p>
      <h3>{node.status === "proposed" ? "Why ARP proposes it" : "What it is"}</h3>
      {node.definition && <p>{node.definition}</p>}
      {quote && <blockquote>“{long && !showAll ? `${quote.slice(0, 400)}…` : quote}”</blockquote>}
      {long && <button type="button" className="secondary" onClick={() => setShowAll(!showAll)}>{showAll ? "Show less" : "Show all"}</button>}
      {source && <p>Source: {source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a> : source.title}{source.page ? `, page ${source.page}` : ""}</p>}
      {node.kind === "BusinessActivity" && node.synonyms.length > 0 && <>
        <h3>Search words</h3>
        <p>{node.synonyms.join(", ")}</p>
        <p className="muted">ARP does not read an English report that has none of these words and no name of another box.</p>
      </>}
      {node.reviewed_by && <p>{node.status === "approved" ? "Approved" : "Decided"} by {node.reviewed_by}.</p>}
      <Failure of={error} />
      {editable && (
        <div className="tb-actions">
          {node.status === "proposed" && <button type="button" disabled={busy} onClick={onApprove}>Approve</button>}
          <button type="button" className="secondary" disabled={busy} onClick={onReject}>Reject</button>
        </div>
      )}
    </SidePanel>
  );
}
