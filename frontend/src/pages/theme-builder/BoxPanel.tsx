import { OriginalLink } from "../../components/OriginalPage";
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { typedApi, unwrap } from "../../api/typedClient";
import { codeLines, type GraphEdge, type GraphNode } from "../../lib/themeGraphView";
import { NamedAsRisk } from "../../features/rd_lab/risks/ThemeRisks";
import type { S } from "../../types";
import type { ThemeRef } from "./address";
import { KIND_NAME, linksOf, type Link } from "./graphLayout";
import { Failure, SidePanel } from "./parts";

type Source = GraphNode["sources"][number];
type BomLine = S["BomLine"];

const LANGUAGE = new Intl.DisplayNames("en", { type: "language" });
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** Who proposed a box: ARP for a model or a data import. "system" copied it from the description and does not know who typed it. */
const proposedBy = ({ kind, id }: GraphNode["proposer"]) =>
  kind === "model" || id.startsWith("strata-") ? "by ARP " : id === "system" ? "" : `by ${id} `;

/** Everything known about a box: what it is, its codes and links, what it needs, and where all of it comes from. */
export function BoxPanel({ of, node, nodes, edges, actions, error, onPick, onClose }: {
  of: ThemeRef; node: GraphNode; nodes: GraphNode[]; edges: GraphEdge[]; actions?: ReactNode; error?: unknown; onPick: (node: GraphNode) => void; onClose: () => void;
}) {
  const path = { taxonomy_id: of.taxonomyId, version: of.version };
  const codes = useQuery({
    queryKey: ["theme-graph-codes", of.taxonomyId, of.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}/codes", { params: { path } })),
  });
  const boms = useQuery({
    queryKey: ["theme-graph-boms", of.taxonomyId, of.version],
    queryFn: async () => unwrap(await typedApi.GET("/api/boms/{taxonomy_id}/{version}", { params: { path } })),
  });
  const codeRows = codeLines(codes.data?.filter((c) => c.node_id === node.node_id) ?? [], node.industry_codes);
  const lines = boms.data?.filter((b) => b.node_id === node.node_id).flatMap((b) => b.lines).filter((l) => l.status !== "rejected") ?? [];
  const names = [...node.abbreviations, ...(node.kind === "BusinessActivity" ? [] : node.synonyms)];
  const translations = Object.entries(node.translations);
  const links = linksOf(node, nodes, edges);
  return (
    <SidePanel title={node.name} onClose={onClose}>
      <p>{KIND_NAME[node.kind]}</p>
      {node.definition && <><h3>{node.status === "proposed" ? "Why ARP proposes it" : "What it is"}</h3><p>{node.definition}</p></>}
      {(names.length > 0 || translations.length > 0) && <>
        <h3>Also called</h3>
        {names.length > 0 && <p>{names.join(", ")}</p>}
        {translations.map(([language, words]) => <p key={language}>{LANGUAGE.of(language)}: {words}</p>)}
      </>}
      {codeRows.length > 0 && <><h3>Codes</h3>{codeRows.map((row) => <p key={row}>{row}</p>)}</>}
      {(["Upstream", "Downstream", "Other links"] as const).map((side) => <Links key={side} title={side} links={links.filter((l) => l.side === side)} onPick={onPick} />)}
      {lines.length > 0 && <><h3>Quantities and costs</h3><BomTable lines={lines} /></>}
      {node.kind === "BusinessActivity" && node.synonyms.length > 0 && <>
        <h3>Search words</h3>
        <p>{node.synonyms.join(", ")}</p>
        <p className="muted">ARP does not read an English report that has none of these words and no name of another box.</p>
      </>}
      {node.kind !== "Theme" && <NamedAsRisk key={node.node_id} words={[...new Set([node.name, ...node.abbreviations, ...node.synonyms])]} />}
      {node.sources.length > 0 && <h3>{node.sources.length === 1 ? "Source" : `${node.sources.length} sources`}</h3>}
      {node.sources.map((s, i) => <SourceQuote key={`${node.node_id} ${i}`} source={s} />)}
      <p className="muted">
        Proposed {proposedBy(node.proposer)}on {DAY.format(new Date(node.proposed_at))}.
        {node.reviewed_by && node.reviewed_at && ` ${node.status === "approved" ? "Approved" : "Decided"} by ${node.reviewed_by} on ${DAY.format(new Date(node.reviewed_at))}.`}
        {node.reviewed_by && node.review_reason && ` “${node.review_reason}”`}
      </p>
      <Failure of={error} />
      {actions && <div className="tb-actions">{actions}</div>}
    </SidePanel>
  );
}

function Links({ title, links, onPick }: { title: string; links: Link[]; onPick: (node: GraphNode) => void }) {
  if (links.length === 0) return null;
  return (
    <>
      <h3>{title}</h3>
      <ul className="tb-links">
        {links.map(({ edge, words, other }) => (
          <li key={edge.edge_id}>
            {words} <button type="button" className="tb-link" onClick={() => onPick(other)}>{other.name}</button>
            {edge.status === "proposed" && " (to check)"}
            {edge.sources[0] && <small>{citation(edge.sources[0])}</small>}
          </li>
        ))}
      </ul>
    </>
  );
}

const citation = (s: Source) => `${s.title}${s.page ? `, page ${s.page}` : ""}`;

function SourceQuote({ source }: { source: Source }) {
  const [showAll, setShowAll] = useState(false);
  const long = source.quote.length > 400;
  return (
    <>
      {source.quote && <blockquote>“{long && !showAll ? `${source.quote.slice(0, 400)}…` : source.quote}”</blockquote>}
      {long && <button type="button" className="secondary" onClick={() => setShowAll(!showAll)}>{showAll ? "Show less" : "Show all"}</button>}
      <p>{source.url ? <OriginalLink title={source.title} src={source.url} quote={source.quote} page={source.page}>{source.title}</OriginalLink> : source.title}{source.page ? `, page ${source.page}` : ""}</p>
    </>
  );
}

const amount = (l: BomLine) => (l.low != null && l.high != null ? `${l.low} to ${l.high}` : String(l.central ?? l.low ?? l.high ?? "")) + ` ${l.unit}`;

function BomTable({ lines }: { lines: BomLine[] }) {
  return (
    <table className="tb-table">
      <tbody>
        {lines.map((l) => (
          <tr key={l.line_id}>
            <td>{l.component ?? (l.kind === "capex" ? "Capital cost" : l.kind)}<small>{citation(l.source)}</small></td>
            <td className="tb-number">{amount(l)}<small>{l.year}{l.status === "proposed" && ", not checked"}</small></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
