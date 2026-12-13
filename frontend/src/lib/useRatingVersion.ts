import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { apiMessage } from "./apiError";
import { fromApi, isFormat2, type Draft, type RatingResults, type RatingSummary, type RatingVersion } from "./ratingBoard";

export interface LoadedVersion {
  rating: RatingSummary; version: RatingVersion; draft: Draft; results: RatingResults; names: Record<string, string>;
}

/** One saved version of a rating with its results and the names of its fields, for the verdict and approve screens.
 * `state` is what to show while there is nothing to draw: loading, an error text, or `old` for a version of the slice-1 format. */
export function useRatingVersion(id: string, v: number): { loaded: LoadedVersion } | { state: "loading" | "old" | { error: string } } {
  const rating = useQuery<RatingSummary>({ queryKey: ["rating", id], queryFn: () => api.getRating(id) });
  const fields = useQuery({ queryKey: ["rating-fields"], queryFn: api.ratingFields });
  const results = useQuery({ queryKey: ["rating-results", id, v], queryFn: () => api.ratingResults(id, v) });
  const failed = rating.error ?? fields.error ?? results.error;
  if (failed) return { state: { error: apiMessage(failed) } };
  if (!rating.data || !fields.data || !results.data) return { state: "loading" };
  const version = rating.data.versions.find((x) => x.version === v);
  if (!version) return { state: { error: `This rating has no version ${v}.` } };
  if (!isFormat2(version)) return { state: "old" };
  const names = Object.fromEntries(fields.data.map((f) => [f.field_id, f.name]));
  return { loaded: { rating: rating.data, version, draft: fromApi(version.definition as never), results: results.data, names } };
}
