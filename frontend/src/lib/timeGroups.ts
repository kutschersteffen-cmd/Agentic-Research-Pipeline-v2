import { isToday } from "./inbox";

const HOUR = 3_600_000;

/** Where a row stands in a list that is read by time: `Last hour`, `Today`, `Yesterday`, else `Earlier`. */
export function timeGroup(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "Earlier";
  const at = new Date(iso);
  const age = now.getTime() - at.getTime();
  if (age >= 0 && age < HOUR) return "Last hour";
  if (isToday(iso, now)) return "Today";
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  return isToday(iso, yesterday) ? "Yesterday" : "Earlier";
}
