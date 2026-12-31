const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const FULL = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];

/** `31 Dec 2026` for `2026-12-31`; the months are fixed English words, whatever the browser would write. */
export function dayText(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : iso;
}

const month = (word: string): number => FULL.findIndex((name) => name === word || name.slice(0, 3) === word || (word === "sept" && name === "september")) + 1;

function exists(year: number, mon: number, day: number): string | null {
  const at = new Date(Date.UTC(year, mon - 1, day));
  const real = mon >= 1 && at.getUTCFullYear() === year && at.getUTCMonth() === mon - 1 && at.getUTCDate() === day;
  return real ? `${String(year).padStart(4, "0")}-${String(mon).padStart(2, "0")}-${String(day).padStart(2, "0")}` : null;
}

/** `2026-12-31` for a typed day in the forms `31 Dec 2026`, `31 December 2026`, `31.12.2026` and `2026-12-31`; null for anything else, also a day that does not exist. */
export function parseDay(text: string): string | null {
  const t = text.trim().toLowerCase();
  let m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(t);
  if (m) return exists(+m[1], +m[2], +m[3]);
  m = /^(\d{1,2})\.(\d{1,2})\.(\d{4})$/.exec(t);
  if (m) return exists(+m[3], +m[2], +m[1]);
  m = /^(\d{1,2})\s+([a-z]+)\s+(\d{4})$/.exec(t);
  return m && month(m[2]) ? exists(+m[3], month(m[2]), +m[1]) : null;
}
