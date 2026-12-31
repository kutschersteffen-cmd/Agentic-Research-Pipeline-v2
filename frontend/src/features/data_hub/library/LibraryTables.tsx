import type { ReactNode } from "react";
import { dateText } from "../../../lib/runs";
import type { Answer, Use } from "./api";
import { bestSentence, documentHref, kindLabel, listHref, markedParts, markedWords, plain, shownValue, hrefOf, valueHref } from "./format";

const open = (href: string | null) => (e: React.MouseEvent) => {
  if (href && !(e.target as HTMLElement).closest("a")) window.location.hash = href.slice(1);
};

const FIGURES = "Companies"; // the one column of counts, right-aligned

/** One kind as a table: the first cell is the link, the whole row opens it. */
function Table({ name, heads, rows }: { name: string; heads: string[]; rows: { key: string; href: string | null; first: ReactNode; rest: ReactNode[] }[] }) {
  return (
    <table className={`co-table lib-table lib-${name.toLowerCase()}`}>
      <caption className="visually-hidden">{name}</caption>
      <thead><tr>{heads.map((h) => <th key={h} scope="col" className={h === FIGURES ? "r" : undefined}>{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} onClick={open(r.href)} data-still={r.href ? undefined : ""}>
            <td>{r.href ? <a href={r.href}>{r.first}</a> : r.first}</td>
            {r.rest.map((cell, i) => <td key={heads[i + 1]} className={heads[i + 1] === FIGURES ? "r" : undefined} data-head={heads[i + 1]}>{cell}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export const Marked = ({ text, mark }: { text: string; mark: string }) => (
  <>{markedParts(text, mark).map((p, i) => (p.marked ? <mark key={i}>{p.text}</mark> : p.text))}</>
);

export function Passages({ rows, q }: { rows: NonNullable<Answer["passages"]>; q: string }) {
  return (
    <ul className="lib-passages">
      {rows.map((p, i) => {
        const sentence = bestSentence(p.text, q);
        return (
          <li key={i}>
            <a href={documentHref(p.doc_id, p.page, sentence)}>{p.document}, p. {p.page}</a>
            <span className="muted">{p.company}</span>
            <p>{markedWords(plain(p.text), q).map((part, n) => (part.marked ? <mark key={n}>{part.text}</mark> : part.text))}</p>
          </li>
        );
      })}
    </ul>
  );
}

export const DocumentTable = ({ rows }: { rows: Answer["documents"]["rows"] }) => (
  <Table name="Documents" heads={["Document", "Company", "Kind", "Published", "Used for"]} rows={rows.map((d) => ({
    key: d.doc_id, href: documentHref(d.doc_id), first: d.title,
    rest: [d.company, [kindLabel(d.kind), d.format].filter(Boolean).join(", "), d.published_at ? dateText(d.published_at) : "—", d.values ? `${d.values.toLocaleString("en")} ${d.values === 1 ? "value" : "values"}` : "Not used yet"],
  }))} />
);

/** Amber only where a person has to look: `To review`. */
export const Status = ({ status }: { status: string }) => (
  <span className="lib-status" data-tone={status === "To review" || status === "Values to review" ? "person" : status === "Running" ? "run" : undefined}>{status}</span>
);

export const ValueTable = ({ rows }: { rows: Answer["values"]["rows"] }) => (
  <Table name="Values" heads={["Value", "Company", "Reads", "Year", "Page", "Status"]} rows={rows.map((v) => ({
    key: String(v.fact_id), href: valueHref(v.fact_id), first: v.field,
    rest: [v.company, <span key="v" className="lib-clamp">{shownValue(v.value, v.unit)}</span>, v.year ?? "—", v.page ? `p. ${v.page}` : "—", <Status key="s" status={v.status} />],
  }))} />
);

function usedBy(uses: Use[]): string {
  if (!uses.length) return "Nothing yet";
  return uses.length > 1 ? `${uses[0].label} and ${uses.length - 1} more` : uses[0].label;
}

export const ResultTable = ({ rows }: { rows: Answer["results"]["rows"] }) => (
  <Table name="Results" heads={["Result", "Kind", "Companies", "Date", "Status", "Used by"]} rows={rows.map((r) => ({
    key: r.run_id, href: hrefOf({ kind: "run", id: r.run_id }), first: r.name,
    rest: [r.kind, r.companies.toLocaleString("en"), dateText(r.created_at), <Status key="s" status={r.status} />, usedBy(r.used_by)],
  }))} />
);

export const ListTable = ({ rows }: { rows: Answer["lists"]["rows"] }) => (
  <Table name="Lists" heads={["List", "Kind", "Size or version", "Date", "Used by"]} rows={rows.map((l) => ({
    key: `${l.kind} ${l.id}`, href: listHref(l), first: l.name,
    rest: [l.kind, l.size ?? "—", l.updated_at ? dateText(l.updated_at) : "—", usedBy(l.used_by)],
  }))} />
);
