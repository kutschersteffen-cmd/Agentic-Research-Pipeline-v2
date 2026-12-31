/** What the excluded keywords do, and a warning when one of them stands in a word for the value. */
export function ExcludedNote({ seeds, excluded }: { seeds: string[]; excluded: string[] }) {
  const words = (k: string) => ` ${(k.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).join(" ")} `;
  const hit = excluded.filter((k) => words(k).trim()).map((k) => ({ k, seed: seeds.find((s) => words(s).includes(words(k))) })).find((h) => h.seed);
  if (hit) return <p className="error-text" role="alert">{hit.k} {hit.seed?.toLowerCase() === hit.k.toLowerCase() ? "is also a word for the value" : `is part of the word for the value ${hit.seed}`}, so no passage with that word would be read. Remove it from one of the two.</p>;
  return <p className="muted">A passage that contains one of these words is not read for this field. Whole words, in the language of the report.</p>;
}
