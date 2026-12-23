import type { ReactNode } from "react";

/** Label and value under each other in the right panel; a row without a value is left out. */
export function Details({ rows }: { rows: [label: string, value: ReactNode][] }) {
  return <dl className="st-details">{rows.filter(([, value]) => value).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}
