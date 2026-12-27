/** Our API's message without the "502: " status prefix. Never a raw body: `request` only ever
 * throws our own `detail` text or the status line, which is empty over HTTP/2 and says nothing to a reader on a crash. */
export const apiMessage = (e: unknown): string =>
  (e instanceof Error ? e.message : String(e)).replace(/^\d{3}:\s*/, "").replace(/^Internal Server Error$/, "The server had a problem") || "The server gave no reason";

/** True for the error `request` throws on a 404 answer. */
export const isNotFound = (e: unknown): boolean => e instanceof Error && /^404\b/.test(e.message);

/** FastAPI's 422 body: `detail` is a list of {loc, msg} objects (pydantic) or of plain strings.
 * Rendered as "spec › screens: msg" / "problem; problem". */
export function formatValidationErrors(errors: ({ loc?: (string | number)[]; msg?: string } | string)[]): string {
  return errors
    .map((e) => {
      if (typeof e === "string") return e;
      const where = (e.loc ?? []).filter((part) => part !== "body").join(" › ");
      const msg = (e.msg ?? "invalid").replace(/^Value error, /, "");
      return where ? `${where}: ${msg}` : msg;
    })
    .join("; ");
}
