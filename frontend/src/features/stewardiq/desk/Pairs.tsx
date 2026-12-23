import type { ReactNode } from "react";

/** Names with their values, one below the other; one without a value is left out. */
export function Pairs({ rows }: { rows: [name: string, value: ReactNode][] }) {
  return <dl className="dk-pairs">{rows.map(([name, value]) => value !== null && value !== undefined && value !== "" && <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
}
