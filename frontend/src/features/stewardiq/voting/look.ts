import type { LineSort } from "./api";
import type { ItemChoice, PeerChoice } from "./company";

/** How a widget is looked at right now. It is not stored with the layout: every visit starts the same way. */
export type Look = {
  /** Vote lines and agenda. */
  againstOnly: boolean;
  timeline: ItemChoice;
  as: "reasons" | "lines" | "cards";
  peers: PeerChoice;
  /** The meeting of the agenda; the newest one unless chosen. */
  meeting: string | null;
  /** The list of proposals. */
  sort: { sort: LineSort; desc: boolean };
};
export const FIRST_LOOK: Look = { againstOnly: false, timeline: "against", as: "reasons", peers: "largest", meeting: null, sort: { sort: "date", desc: true } };

export const PEER_CHOICES: Record<PeerChoice, { label: string; note: string }> = {
  largest: { label: "Largest peers", note: "The eight with the most items" },
  ends: { label: "Lowest and highest", note: "The five highest and the five lowest" },
};
