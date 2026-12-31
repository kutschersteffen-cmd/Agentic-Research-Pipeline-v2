import type { S } from "../../../types";

// The cards of the schema crate: their groups, which ones are shown and what stands on them.

export type SchemaCard = S["SchemaCardRow"];
export type Group = SchemaCard["group"];

export const GROUP_NAMES: Record<Group, string> = {
  standard: "Standard schemas", domain: "Domain modules", research: "Research & news", rulebook: "Rule book & Theme Lab", own: "Own schemas",
};
export const GROUPS = Object.keys(GROUP_NAMES) as Group[];
export const groupOf = (text: string | null): Group | null => GROUPS.find((g) => g === text) ?? null;

/** The cards of a group (null: of all) whose name or technical id contains `text`. */
export function cardsShown(cards: SchemaCard[], group: Group | null, text: string): SchemaCard[] {
  const wanted = text.trim().toLowerCase();
  return cards.filter((c) => (!group || c.group === group) && `${c.name}\n${c.id}`.toLowerCase().includes(wanted));
}

/** The levels of the check rules: the short word on a card in the crate, and what the front card says about it. */
export const CHECKS = [
  { key: "level_1", level: 1, word: "Limits", says: "Each value alone: limits, allowed choices." },
  { key: "level_2", level: 2, word: "Across", says: "Values against each other: part of, sum of, share of." },
  { key: "level_3", level: 3, word: "Plausible", says: "Plausibility against last year or another source. A note only." },
] as const;

/** Why a card has no numbers. */
export const missingText = (card: SchemaCard) => (card.schema_id ? "Not in the register yet." : "Theme Lab makes one schema per theme from this list.");

const BEHIND = 4;
/** The cards of the holder by how deep they stand: 0 in front, 1 to 4 behind it, and -1 the one before, which leaves or comes back when a
 * card is turned. After the last card comes the first. */
export function inHolder(cards: SchemaCard[], front: number): { card: SchemaCard; depth: number }[] {
  const behind = Math.min(BEHIND, cards.length - 1);
  const depths = Array.from({ length: behind + 1 }, (_, i) => i);
  if (cards.length > BEHIND + 1) depths.unshift(-1);
  return depths.map((depth) => ({ card: cards[(front + depth + cards.length) % cards.length], depth }));
}
