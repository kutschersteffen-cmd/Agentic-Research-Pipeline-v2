import { WAY_NAMES } from "../theme-builder/stagesLogic";
import { searchHref } from "../theme-builder/address";
import { count } from "../theme-builder/parts";
import { refOf, type CompanyRating, type ThemeState } from "../theme-builder/themeApi";

/** "Found by: industry." for the panel of a company; nothing for a run that had no ways. */
export function FoundBy({ rating }: { rating: Pick<CompanyRating, "found_by"> }) {
  const ways = rating.found_by;
  if (!ways || ways.length === 0) return null;
  return <p>Found by: {ways.map((w) => WAY_NAMES[w] ?? w).join(", ")}.</p>;
}

/** Above the list of Result while something is open in Review: the numbers are preliminary. Nothing while both are 0. */
export function Preliminary({ theme }: { theme: ThemeState }) {
  const { points_open: points, clear_open: clear } = theme.ratings;
  const parts = [points > 0 && count(points, "point", "points"), clear > 0 && count(clear, "clear result", "clear results")].filter(Boolean);
  if (parts.length === 0) return null;
  const href = searchHref(refOf(theme), "review");
  return <p className="tb-note" data-tone="warn" role="status">Preliminary. {parts.join(" and ")} {parts.length === 1 && points + clear === 1 ? "is" : "are"} open. <a href={href}>Go to Review</a></p>;
}
