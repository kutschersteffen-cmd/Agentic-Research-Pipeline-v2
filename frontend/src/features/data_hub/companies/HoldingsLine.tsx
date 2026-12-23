import { useHoldingsText } from "../release/useHoldingsText";
import type { useHolders } from "./companyQueries";

type Holders = ReturnType<typeof useHolders>["holders"];

/** Which holdings the company page shows: the newest date among its holders, and who released it. */
export function HoldingsLine({ holders }: { holders: Holders }) {
  const newest = holders.reduce<string | null>((day, h) => (h.as_of_date && (!day || h.as_of_date > day) ? h.as_of_date : day), null);
  const text = useHoldingsText(newest, holders.filter((h) => h.as_of_date === newest).map((h) => h.holder_id));
  return text && <p className="muted">{text}</p>;
}
