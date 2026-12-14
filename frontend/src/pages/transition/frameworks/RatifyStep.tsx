import { criteriaCount, type Fields, type Framework } from "../../../lib/frameworks";
import type { Me } from "../../../lib/reviewKeys";

/** Step 6: the one decision box of the builder. What it offers depends on the version's state and on who looks. */
export function RatifyStep({ fields, version, me, schemaName, busy, error, act }: {
  fields: Fields; version: Framework | null; me: Me | null; schemaName: string | undefined; busy: boolean; error: string | null;
  act: (what: "submit" | "ratify" | "return") => void;
}) {
  const status = version?.status ?? "draft";
  const mine = !version || version.author === me?.user_id;
  const summary = `${fields.name || "New framework"} v${version?.version ?? 1}: schema ${schemaName ?? "none"}, ${version ? criteriaCount(version.pillars) : 0} barrier criteria, ${fields.scoring.rules.length} rules.`;
  return (
    <section className="card fw-decision" aria-label="Ratify and publish" data-box="decision">
      <p>{summary}</p>
      {status === "draft" && mine && me && me.role !== "viewer" && (
        <button type="button" disabled={busy} onClick={() => act("submit")}>Submit for ratification</button>
      )}
      {status === "draft" && !mine && <p className="muted">This draft belongs to {version?.author}.</p>}
      {status === "to_ratify" && me?.role === "approver" && !mine && (
        <div className="fw-actions">
          <button type="button" disabled={busy} onClick={() => act("ratify")}>Ratify</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => act("return")}>Return to author</button>
        </div>
      )}
      {status === "to_ratify" && !(me?.role === "approver" && !mine) && <p>Waiting for a second person to ratify.</p>}
      {status === "live" && version && <p>Live since {version.ratified_at?.slice(0, 10)}, ratified by {version.ratified_by}.</p>}
      {status === "retired" && <p className="muted">This version is retired; a newer one is live.</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </section>
  );
}
