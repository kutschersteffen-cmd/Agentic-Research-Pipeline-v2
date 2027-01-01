/** How many a tab or a filter holds, after its word: quieter than the word, with a thousands separator. Nothing while the number is unknown. */
export function Count({ n }: { n: number | null | undefined }) {
  return n == null ? null : <> <span className="count">{n.toLocaleString("en-US")}</span></>;
}
