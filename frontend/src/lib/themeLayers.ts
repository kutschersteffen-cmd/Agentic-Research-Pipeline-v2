
/** An API error's message without its "NNN: " status prefix. */
export function errorDetail(e: unknown): string {
  return String(e instanceof Error ? e.message : e).replace(/^\d{3}: /, "");
}
