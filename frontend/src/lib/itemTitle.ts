import type { ReviewItem } from "../types";
import { fieldTitle } from "./fieldNames";
import { GAP } from "./gap.ts";

/** A review item's title: `<name> · <field>` for an extraction value, `<name> · <activity name>` for a theme
 * match, else its kind. */
export function itemTitle(item: ReviewItem): string {
  const { name, field, field_id, activity_name } = item.payload;
  const fieldName = (field as { field_name?: string } | undefined)?.field_name;
  const what = fieldName ? fieldTitle(fieldName) : typeof field_id === "string" ? field_id : activity_name;
  return typeof name === "string" && typeof what === "string" ? `${name}${GAP}${what}` : item.kind;
}
