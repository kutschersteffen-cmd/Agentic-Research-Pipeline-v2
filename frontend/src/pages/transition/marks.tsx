import type { OverlayStatus, Rating } from "../../lib/transitionWorkbench";
import { statusLabel } from "../../lib/transitionWorkbench";
import { pillarLabel, ratingWord, type PillarRating } from "../../lib/frameworkAssess";

const RATING_WORD: Record<Rating, string> = { H: "high feasibility", M: "moderate", L: "low feasibility" };

/** A barrier rating: square dot plus the letter, coloured by the status scale (H is the feasible end). */
export function RatingMark({ rating }: { rating: Rating }) {
  return (
    <span className={`ti-rating ti-rating-${rating}`} title={RATING_WORD[rating]}>
      <span className="ti-dot" aria-hidden="true" />
      {rating}
    </span>
  );
}

/** D20 status label; amber only for ✎ Proposed (the One Signal Rule). */
export function StatusMark({ status, hasBundled = true }: { status: OverlayStatus; hasBundled?: boolean }) {
  return <span className={`ti-status ti-status-${status}${status === "proposed" ? " proposed-tag" : ""}`}>{statusLabel(status, hasBundled)}</span>;
}

/** A segmented 8px bar of ten segments with 2px gaps. */
export function SegBar({ lit, tone = "ink" }: { lit: number; tone?: "ink" | "risk" }) {
  return (
    <span className={`ti-seg ti-seg-${tone}`} aria-hidden="true">
      {Array.from({ length: 10 }, (_, i) => <span key={i} className={i < lit ? "on" : undefined} />)}
    </span>
  );
}

const PILLAR_KEYS = ["regulation", "technology", "demand", "economics"] as const;

/** The four barrier pillars as R T D E dots: hollow supports, half partly, full blocks, faint ring not rated. */
export function PillarDots({ pillars }: { pillars: Record<(typeof PILLAR_KEYS)[number], PillarRating | null> }) {
  return (
    <span className="pd-row">
      {PILLAR_KEYS.map((key) => (
        <span key={key} role="img" className="pd" data-rating={pillars[key] ?? "none"} aria-label={`${pillarLabel(key)}: ${ratingWord(pillars[key])}`} />
      ))}
    </span>
  );
}
