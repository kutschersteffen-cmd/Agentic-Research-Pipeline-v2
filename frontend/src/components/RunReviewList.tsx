import { fieldTitle } from "../lib/fieldNames";
import { valueLabel } from "../lib/fieldValue";
import { ConfidenceBadge, VerdictBadge } from "./ConfidenceBadge";
import { CitationList } from "./CitationList";
import type { ActiveSource } from "./SourcePanel";
import { ReviewControls } from "./ReviewControls";
import { api } from "../api/client";
import { flaggedReasons } from "../lib/reviewKeys";
import { BarrierItemFields } from "./BarrierReview";
import type { Citation, ExtractedField, ReviewDecision, ReviewItem, ReviewItemKind, ReviewableRunKind } from "../types";
import { GAP } from "../lib/gap";

// eslint-disable-next-line react-refresh/only-export-components
export const REVIEW_KIND_LABEL: Record<ReviewableRunKind, string> = {
  theme: "Thematic universe",
  extraction: "Data-point extraction",
  identity: "Identity resolution",
  transition_plan: "Transition plan",
  transition_barrier_derivation: "Transition barrier ratings",
  discovery: "Document discovery",
};

const SUBMIT_FNS: Partial<Record<ReviewableRunKind, (runId: string, body: unknown) => Promise<unknown>>> = {
  theme: api.submitThemeReview,
  transition_plan: api.submitTransitionPlanReview,
};

const THEME_TIERS = ["High", "Medium", "Low", "None"]; // what the theme review route takes as a corrected tier

// Kinds without a per-item history endpoint get no History button.
const HISTORY_FNS: Partial<Record<ReviewableRunKind, (runId: string, itemKey: string) => Promise<unknown>>> = {
  transition_plan: api.getTransitionPlanReviewHistory,
};

/** "C1:net_zero_target" reads as "C1 · net zero target" when an item carries no name. */
const readableKey = (key: string) => key.split(":").map((p) => p.replace(/_/g, " ")).join(GAP);


function isCitationArray(v: unknown): v is Citation[] {
  return Array.isArray(v) && v.every((c) => c && typeof c === "object" && "quote" in c && "doc_type" in c);
}

/** Renders whatever a pending review item happens to carry: the fields
 * every run kind's flagged payload tends to share (item identity, a
 * confidence/verdict, citations) get the same badges/CitationList used
 * everywhere else in the app; anything kind-specific that doesn't map to a
 * known field stays available, just tucked behind "Full record" instead of
 * dominating the card the way a top-level JSON.stringify dump used to. */
export function ReviewItemFields({ item, onOpenSource, reviewKind }: { item: Record<string, unknown>; onOpenSource?: (s: ActiveSource) => void; reviewKind?: ReviewItemKind }) {
  const barrier = reviewKind === "barrier_cell";
  const discovery = reviewKind === "discovered_document" || reviewKind === "no_documents";
  const known = new Set([...(barrier ? ["code", "region", "kind", "current", "proposed", "values", "not_counted"] : []), "item_key", "currency", "queued_at", "company_id", "name", "ticker", "confidence", "verdict", "citations", "field", "field_id", "issuer_key", "issuer_scheme", "schema_id", "run_id", "reason_codes", "route_reasons", "adjudicator_rationale", "rationale", "failed_step_label", "error", ...(discovery ? ["url", "company_match", "homepage_used", "homepage_unreachable", "crawl_error"] : [])]);
  // Per-field extraction rows carry the field itself; old rows keep these at top level.
  const field = (item.field ?? null) as { field_name?: string; value?: unknown; value_state?: ExtractedField["value_state"]; unit?: string | null; period_end?: string | null; citations?: unknown; confidence?: number } | null;
  const citations = item.citations ?? field?.citations;
  const confidence = typeof item.confidence === "number" ? item.confidence : field?.confidence;
  const reasons = flaggedReasons(item);
  const rest = Object.fromEntries(Object.entries(item).filter(([k]) => !known.has(k)));
  const hasRest = Object.keys(rest).length > 0;

  return (
    <div>
      <div className="run-progress-header">
        <strong>
          {(item.name as string | undefined) ?? readableKey(item.item_key as string)}
          {item.ticker ? <span className="muted"> ({item.ticker as string})</span> : null}
        </strong>
        <span>
          {typeof item.verdict === "string" && <VerdictBadge verdict={item.verdict} />}{" "}
          {typeof confidence === "number" && <ConfidenceBadge value={confidence} />}
        </span>
      </div>
      {barrier && <BarrierItemFields item={item} />}
      {reviewKind === "discovered_document" && (
        <p>
          <span className="mono">{String(item.url ?? "")}</span>
          <span className="muted">{GAP}company match: {String(item.company_match ?? "").replaceAll("_", " ")}</span>
        </p>
      )}
      {reviewKind === "no_documents" && (
        <p className="muted">
          {item.homepage_unreachable ? `Homepage unreachable: ${String(item.crawl_error ?? "")}` : item.homepage_used ? `Homepage ${String(item.homepage_used)} had no documents` : "No homepage found"}
        </p>
      )}
      {field?.field_name && (
        <p>
          {fieldTitle(field.field_name)}: <strong>{valueLabel({ ...field, currency: item.currency as string | null | undefined } as unknown as ExtractedField)}</strong>
          {"period_end" in field && <span className="muted">{GAP}{field.period_end ?? "period unspecified"}</span>}
        </p>
      )}
      {reasons.length > 0 && <p className="muted">Flagged: {reasons.map((c) => c.replaceAll("_", " ")).join(", ")}</p>}
      {typeof item.failed_step_label === "string" && (
        <p className="error-text" role="alert">
          Stopped at {item.failed_step_label}: {String(item.error ?? "")}
        </p>
      )}
      {Boolean(item.adjudicator_rationale || item.rationale) && <p>{(item.adjudicator_rationale ?? item.rationale) as string}</p>}
      {isCitationArray(citations) && onOpenSource && (
        <>
          <p className="muted">Citations:</p>
          <CitationList citations={citations} onOpenSource={onOpenSource} />
        </>
      )}
      {hasRest && (
        <details className="inline-block">
          <summary className="muted" style={{ cursor: "pointer" }}>
            Full record
          </summary>
          <pre className="review-json">{JSON.stringify(rest, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}

export interface QueueItem {
  kind: ReviewableRunKind;
  runId: string;
  item: Record<string, unknown>;
  review: ReviewItem;
}

// eslint-disable-next-line react-refresh/only-export-components
export const fromReviewItem = (r: ReviewItem): QueueItem => ({ kind: r.run_type, runId: r.run_id, item: { ...r.payload, item_key: r.item_key, currency: r.currency }, review: r });

/** The decision controls of one queued item, with the endpoint its kind decides through; `Nothing to decide here.` when it has none. */
export function ItemControls({ q, current, reviewer, onOpenSource, onDone }: {
  q: QueueItem;
  current?: ReviewDecision;
  reviewer: string;
  onOpenSource?: (s: ActiveSource) => void;
  onDone: (recorded: ReviewDecision) => void;
}) {
  if (q.review.kind === "other" && !SUBMIT_FNS[q.kind] && q.kind !== "extraction") return <p className="muted">Nothing to decide here.</p>;
  return (
    <ReviewControls
      runId={q.runId}
      itemKey={q.review.item_key}
      current={current}
      reviewer={reviewer}
      submitFn={SUBMIT_FNS[q.kind]}
      historyFn={HISTORY_FNS[q.kind] ?? null}
      valueOptions={q.kind === "theme" ? THEME_TIERS : undefined}
      item={q.review.kind === "other" && q.kind !== "extraction" ? undefined : q.review}
      onOpenSource={onOpenSource}
      onDone={onDone}
    />
  );
}
