const sentences = (text: string): string[] => text.split(/(?<=[.!?])\s+/).map((s) => s.trim()).filter(Boolean);

/** What `instructions` say beyond `description`: the sentences the description has already are left out. */
export function addedTo(description: string | null | undefined, instructions: string | null | undefined): string {
  const known = new Set(sentences(description ?? ""));
  return sentences(instructions ?? "").filter((s) => !known.has(s)).join(" ");
}
