const sentences = (text: string): string[] => text.split(/(?<=[.!?])\s+/).map((s) => s.trim()).filter(Boolean);

/** What `instructions` say beyond `description`. Sentences the description has already are named, not repeated: the model reads them all. */
export function addedTo(description: string | null | undefined, instructions: string | null | undefined): string {
  const known = new Set(sentences(description ?? ""));
  const all = sentences(instructions ?? "");
  const added = all.filter((s) => !known.has(s));
  return (added.length < all.length ? ["As described above.", ...added] : added).join(" ");
}
