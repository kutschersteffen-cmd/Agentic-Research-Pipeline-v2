/** What the excluded keywords do, and a warning when one of them is also a word the search looks for. */
export function ExcludedNote({ seeds, excluded }: { seeds: string[]; excluded: string[] }) {
  const lower = new Set(seeds.map((k) => k.toLowerCase()));
  const both = excluded.filter((k) => lower.has(k.toLowerCase()));
  if (both.length) return <p className="error-text" role="alert">{both.join(", ")} is also a seed keyword, so none of its passages would be read. Remove it from one of the two.</p>;
  return <p className="muted">A passage that contains one of these words is not read for this field. Whole words, in the language of the report.</p>;
}
