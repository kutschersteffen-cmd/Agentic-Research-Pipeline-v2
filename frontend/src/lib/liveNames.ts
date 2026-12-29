import { createContext, useContext, type ReactNode } from "react";

/** What a text of an answer shows for the names in it. Null: the text stays as it is. */
export type ShowNames = (text: string) => ReactNode;
export const LiveNames = createContext<ShowNames | null>(null);
export const useLiveNames = () => useContext(LiveNames);

/** The legal form at the end of a name: people and answers leave it out. */
const FORM = /[\s,]+(?:AG|SE|KGaA|GmbH|plc|PLC|Inc\.?|Corp\.?|Corporation|N\.?V\.?|S\.?A\.?|S\.?p\.?A\.?|Ltd\.?|Limited|ASA|AB|A\/S|Oyj|& Co\.?.*)$/;
export const shortName = (name: string): string => {
  const short = name.replace(FORM, "").trim();
  return short === name || short.length < 3 ? name : shortName(short);
};

export type Piece = { text: string; name?: string };
const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Splits `text` at the first mention of each of `names` (their full or short form, as whole words, in the same case). */
export function splitAtNames(text: string, names: string[]): Piece[] {
  const forms = new Map(names.flatMap((n) => [[n, n], [shortName(n), n]] as [string, string][]));
  if (forms.size === 0) return [{ text }];
  const any = new RegExp(`(?<![\\p{L}\\d])(?:${[...forms.keys()].sort((a, b) => b.length - a.length).map(escaped).join("|")})(?![\\p{L}\\d])`, "gu");
  const pieces: Piece[] = [];
  const seen = new Set<string>();
  let at = 0;
  for (const m of text.matchAll(any)) {
    const name = forms.get(m[0])!;
    if (seen.has(name)) continue;
    seen.add(name);
    if (m.index > at) pieces.push({ text: text.slice(at, m.index) });
    pieces.push({ text: m[0], name });
    at = m.index + m[0].length;
  }
  if (at < text.length) pieces.push({ text: text.slice(at) });
  return pieces;
}
