import { useUniverse } from "../lib/useUniverse";
import type { RunManifest } from "../types";

/** "29 screened · 9 exposed …" and the way to the review. */
export function UniverseLine({ runs }: { runs: RunManifest[] | null }) {
  const universe = useUniverse(runs);
  if (!universe) return null;
  return (
    <p className="rdlab-universe">
      {universe.text} · <a href={`#/review/theme/${encodeURIComponent(universe.run.run_id)}`}>Open the review</a>
    </p>
  );
}
