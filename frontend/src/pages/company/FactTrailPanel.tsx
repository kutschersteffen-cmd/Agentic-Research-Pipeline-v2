import { api } from "../../api/client";
import { FileLink } from "../../components/FileLink";
import { valueLabel } from "../../lib/fieldValue";
import { dateText } from "../../lib/runs";
import type { ExtractedField, FactCitation, FactTrail } from "../../types";
import { FactStatus } from "./FactsTable";
import { ModelSteps } from "./ModelSteps";
import { sourceLabel } from "./companyQuery";
import { GAP } from "../../lib/gap";

const day = (iso: string | null) => (iso ? iso.slice(0, 10) : "now");

/** Where one fact's value came from, newest version first: the observation, its citations (each opens the document at its
 * page), its model calls, the provider load, every review decision and what it was published as. The content of the `Source` tab; `Close source` ends it. */
export function FactTrailPanel({ trail, error, onClose, onOpenCitation }: {
  trail: FactTrail | null;
  error: string;
  onClose: () => void;
  onOpenCitation: (c: FactCitation) => void;
}) {
  return (
    <div className="trail-panel">
      {error && <p className="error-text" role="alert">{error}</p>}
      {!trail && !error && <p className="muted loading" role="status">Loading…</p>}
      {trail && (
        <ol className="trail-versions">
          {[...trail.versions].reverse().map((v) => (
            <li key={v.fact_id} className={v.valid_to ? "trail-version superseded" : "trail-version"}>
              <div className="trail-version-head">
                <strong className="mono">{valueLabel({ ...v.observation, value: v.observation.value as ExtractedField["value"] })}</strong>
                <FactStatus status={v.status} />
              </div>
              <p className="muted mono">
                {v.valid_to ? `${day(v.valid_from)} → ${day(v.valid_to)}` : `current since ${day(v.valid_from)}`}{GAP}{sourceLabel(v)}
              </p>
              <dl className="trail-facts">
                <dt>Observed</dt>
                <dd className="mono">
                  {v.observation.source_kind}
                  {v.observation.run_id && `${GAP}run ${v.observation.run_id}`}
                  {v.observation.confidence != null && `${GAP}confidence ${v.observation.confidence.toFixed(2)}`}
                  {v.observation.route && `${GAP}${v.observation.route.replace("_", "-")}`}
                </dd>
                {v.load && (
                  <>
                    <dt>Load</dt>
                    <dd className="mono">{v.load.source_name}{GAP}loaded {v.load.fetched_at.slice(0, 16).replace("T", " ")}</dd>
                  </>
                )}
              </dl>
              <FileLink
                className="link-button" url={api.auditPackageObservationUrl(v.observation.id)}
                name={`audit-observation-${v.observation.id}.zip`}
              >
                Audit package
              </FileLink>
              {v.citations.length > 0 && (
                <ul className="trail-citations">
                  {v.citations.map((c, i) => (
                    <li key={i}>
                      <button type="button" className="link-button" onClick={() => onOpenCitation(c)}>
                        {c.title}{c.page != null ? `, p. ${c.page}` : ""}
                      </button>
                      <span className="muted"> {c.role}</span>
                      {!c.grounded && <span className="badge badge-low" title="The quote was not found in the source when re-checked">not verified</span>}
                      {c.quote && <q className="source-panel-quote">{c.quote}</q>}
                    </li>
                  ))}
                </ul>
              )}
              <ModelSteps version={v} />
              {v.decisions.length > 0 && (
                <ul className="trail-decisions">
                  {v.decisions.map((d, i) => (
                    <li key={i}>
                      <span className="mono">{day(d.decided_at)}</span> {d.decision ?? "comment"}
                      {d.reviewer && <> by {d.reviewer}</>}
                      {d.comment && <span className="muted"> — {d.comment}</span>}
                    </li>
                  ))}
                </ul>
              )}
              {v.published.length > 0 && (
                <>
                  <h3>Published</h3>
                  <ul className="trail-published">
                    {v.published.map((p) => (
                      <li key={p.fact_id}>
                        Version {p.version}{GAP}{dateText(p.valid_from)}{p.restored && ", restored"}{p.withdrawn_at && `, withdrawn ${dateText(p.withdrawn_at)}`}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </li>
          ))}
        </ol>
      )}
      <button type="button" className="link-button source-panel-close" onClick={onClose}>Close source</button>
    </div>
  );
}
