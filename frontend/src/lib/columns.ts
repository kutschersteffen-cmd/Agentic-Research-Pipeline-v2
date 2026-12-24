/** Which columns of a table say something: at least one row has a value there. The others are left out (DESIGN.md, "say it once"). */
export const filled = <Row, Id extends string>(rows: Row[], columns: Record<Id, (row: Row) => unknown>): Set<Id> =>
  new Set((Object.keys(columns) as Id[]).filter((id) => rows.some((row) => { const v = columns[id](row); return v !== null && v !== undefined && v !== ""; })));

/** The one value every row shares, or null when they differ or there is only one row. */
export function sameInAll<Row>(rows: Row[], value: (row: Row) => string | null | undefined): string | null {
  const first = rows.length > 1 ? value(rows[0]) : null;
  return first && rows.every((row) => value(row) === first) ? first : null;
}
