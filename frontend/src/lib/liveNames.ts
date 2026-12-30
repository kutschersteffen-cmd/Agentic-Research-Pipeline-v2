import { createContext, useContext, type ReactNode } from "react";

/** What a text of an answer shows for the names in it. Null: the text stays as it is. */
export type ShowNames = (text: string) => ReactNode;
/** The same for one answer: `said` are the values in its data (`valuesIn`). */
export type ShowNamesOf = (text: string, said: Set<string>) => ReactNode;
export const LiveNames = createContext<ShowNames | null>(null);
export const useLiveNames = () => useContext(LiveNames);

/** The legal form at the end of a name: people and answers leave it out. */
const FORMS = "AG|SE|KGaA|GmbH|plc|PLC|Inc\\.?|Corp\\.?|Corporation|N\\.?V\\.?|S\\.?A\\.?|S\\.?p\\.?A\\.?|Ltd\\.?|Limited|ASA|AB|A\\/S|Oyj";
const FORM = new RegExp(`[\\s,]+(?:${FORMS}|& Co\\.?.*)$`);
const FORM_NEXT = new RegExp(`^ (?:${FORMS})(?![\\p{L}\\d])`, "u");
export const shortName = (name: string): string => {
  const short = name.replace(FORM, "").trim();
  return short === name || short.length < 3 ? name : shortName(short);
};

export type Piece = { text: string; name?: string };
const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

const plain = (name: string) => shortName(name).toLowerCase();

/** Every text value in the data of an answer, as a name is compared: without its legal form, in small letters. */
export function valuesIn(data: unknown, into = new Set<string>()): Set<string> {
  if (typeof data === "string") into.add(plain(data));
  else if (data && typeof data === "object") for (const v of Object.values(data)) valuesIn(v, into);
  return into;
}

/** `Siemens` in `Siemens Energy`: a further word with a capital makes it another company. A legal form does not. */
const goesOn = (rest: string) => /^[ \-]\p{Lu}/u.test(rest) && !FORM_NEXT.test(rest);

/** Splits `text` at the first mention of each of `names`, as whole words, in the same case. A wrong company is worse than none, and many short
 * names are words too (Target, Next): a name without its legal form counts only where the answer's data names that company. */
export function splitAtNames(text: string, names: string[], said: Set<string> = new Set()): Piece[] {
  const forms = new Map(names.flatMap((n) => [[n, n], [shortName(n), n]] as [string, string][]));
  if (forms.size === 0) return [{ text }];
  const any = new RegExp(`(?<![\\p{L}\\d])(?:${[...forms.keys()].sort((a, b) => b.length - a.length).map(escaped).join("|")})(?![\\p{L}\\d])`, "gu");
  const pieces: Piece[] = [];
  const seen = new Set<string>();
  let at = 0;
  for (const m of text.matchAll(any)) {
    const name = forms.get(m[0])!;
    if (seen.has(name)) continue;
    if (shortName(m[0]) === m[0] && (!said.has(plain(name)) || goesOn(text.slice(m.index + m[0].length)))) continue;
    seen.add(name);
    if (m.index > at) pieces.push({ text: text.slice(at, m.index) });
    pieces.push({ text: m[0], name });
    at = m.index + m[0].length;
  }
  if (at < text.length) pieces.push({ text: text.slice(at) });
  return pieces;
}
