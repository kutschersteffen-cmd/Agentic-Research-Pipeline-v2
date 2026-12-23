import { useHoldingsText } from "../release/useHoldingsText";
import type { useHolders } from "./companyQueries";

type Holders = ReturnType<typeof useHolders>["holders"];

/** The date all holders share; null when they differ, then each row names its own. */
export const sharedDate = (holders: Holders): string | null => (holders.every((h) => h.as_of_date === holders[0].as_of_date) ? holders[0]?.as_of_date ?? null : null);

/** Which holdings the company page shows, and who released them. */
export function HoldingsLine({ holders }: { holders: Holders }) {
  const text = useHoldingsText(sharedDate(holders), holders.filter((h) => h.kind === "portfolio").map((h) => h.holder_id));
  return text && <p className="muted">{text}</p>;
}
