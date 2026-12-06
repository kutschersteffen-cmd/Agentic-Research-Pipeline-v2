import type { ReviewItem } from "../types";

/** A review item's title: `<name> · <field id>` when its payload has both, else its kind. */
export function itemTitle(item: ReviewItem): string {
  const { name, field_id } = item.payload;
  return typeof name === "string" && typeof field_id === "string" ? `${name} · ${field_id}` : item.kind;
}
