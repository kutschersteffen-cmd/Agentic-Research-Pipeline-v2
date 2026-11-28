/**
 * Pure-logic helpers for StewardIQ Workspace 1: Triage Inbox (Feature F26).
 * Enforces Tiered Four-Eyes (R1), Proxy Focus Mode, keyboard shortcuts (J/K/A/Esc), and Inbox Zero.
 */

export type TriageCategory =
  | "broken_commitment"
  | "proxy_conflict_shield"
  | "voice_l3_validation"
  | "e6_outreach_advocacy"
  | "sla_stall_trigger"
  | "zero_form_capture"
  | string;

export const TRIAGE_CATEGORIES: readonly { id: string; label: string }[] = [
  { id: "broken_commitment", label: "Broken Commitment (Watchdog)" },
  { id: "proxy_conflict_shield", label: "Proxy Conflict Shield" },
  { id: "voice_l3_validation", label: "VOICE L3+ Validation" },
  { id: "e6_outreach_advocacy", label: "E6 Outreach & Advocacy" },
  { id: "sla_stall_trigger", label: "SLA Stall Trigger" },
  { id: "zero_form_capture", label: "Zero-Form Capture" },
];

export type TriageItem = {
  id: string;
  category: TriageCategory;
  title?: string;
  issuer_name?: string;
  company_uuid?: string | null;
  proposed_by?: string;
  status: "pending" | "ratified" | "rejected" | string;
  requires_approver?: boolean;
  is_proxy_related?: boolean;
  proxyRelevant?: boolean;
  mandate_overlay_ids?: string[];
  evidence_id?: string | null;
  exposure_eur?: number;
};

export type TriageFilter = {
  tab?: "pending" | "ratified" | "all";
  status?: "pending" | "ratified" | "all";
  proxyOnly?: boolean;
  proxyMode?: boolean;
  category?: TriageCategory | "all";
  mandateId?: string | null;
};

export function filterTriageItems<T extends Record<string, unknown>>(items: readonly T[], filter: TriageFilter = {}): T[] {
  const statusFilter = filter.tab ?? filter.status ?? "pending";
  const proxyOnly = Boolean(filter.proxyOnly || filter.proxyMode);
  return items.filter((item) => {
    const st = String(item.status ?? "pending").toLowerCase();
    if (statusFilter !== "all" && st !== statusFilter) return false;
    if (proxyOnly) {
      const cat = String(item.category ?? "").toLowerCase();
      const isProxy = Boolean(item.proxyRelevant ?? item.is_proxy_related) || cat.includes("proxy") || cat.includes("ballot");
      if (!isProxy) return false;
    }
    if (filter.category && filter.category !== "all" && String(item.category ?? "") !== filter.category) return false;
    const overlays = (item.mandateIds ?? item.mandate_overlay_ids) as string[] | undefined;
    if (filter.mandateId && filter.mandateId !== "house" && Array.isArray(overlays) && !overlays.includes(filter.mandateId)) {
      return false;
    }
    return true;
  });
}

export function canRatifyTriageItem(
  item: TriageItem,
  actorUserId: string,
  actorRole: "viewer" | "analyst" | "approver",
): { allowed: boolean; reason?: string } {
  const actor = actorUserId.trim().toLowerCase();
  if (!actor || actor === "model") {
    return { allowed: false, reason: "Rule R1: human actor identity required ('model' is forbidden)" };
  }
  if (actorRole === "viewer") {
    return { allowed: false, reason: "Viewers cannot ratify triage checkpoints" };
  }
  if (item.status !== "pending") {
    return { allowed: false, reason: "Item is already decided" };
  }
  if (item.requires_approver && actorRole !== "approver") {
    return { allowed: false, reason: "Approver role required for Four-Eyes checkpoint" };
  }
  if (item.proposed_by && actor === item.proposed_by.trim().toLowerCase()) {
    return { allowed: false, reason: "Four-Eyes violation: validator must differ from proposer" };
  }
  return { allowed: true };
}

export type TriageShortcutAction = "next" | "prev" | "ratify" | "close_drawer" | "noop";

const EDITABLE_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT"]);

export function resolveTriageShortcut(
  key: string,
  targetTagName: string,
  tab: "pending" | "ratified",
): TriageShortcutAction {
  if (EDITABLE_TAGS.has(targetTagName.toUpperCase())) {
    return "noop";
  }
  const k = key.length === 1 ? key.toLowerCase() : key;
  if (k === "j") return "next";
  if (k === "k") return "prev";
  if (k === "a") return tab === "pending" ? "ratify" : "noop";
  if (k === "Escape") return "close_drawer";
  return "noop";
}

export function handleTriageShortcut(
  event: Record<string, unknown>,
  state: Record<string, unknown>,
): Record<string, unknown> {
  const key = String(event.key ?? "");
  const target = (event.target ?? {}) as Record<string, unknown>;
  const tagName = String(target.tagName ?? "BODY").toUpperCase();
  const items = Array.isArray(state.items) ? (state.items as Record<string, unknown>[]) : [];
  const filter = String(state.filter ?? state.tab ?? "pending").toLowerCase();
  const currentIdx = Number.isFinite(Number(state.selectedIndex)) ? Number(state.selectedIndex) : 0;

  if (EDITABLE_TAGS.has(tagName)) {
    return { action: "noop", handled: false, selectedIndex: currentIdx };
  }

  const lower = key.length === 1 ? key.toLowerCase() : key;
  if (lower === "Escape") {
    return {
      action: "close_drawer",
      handled: true,
      modalOpen: false,
      drawerOpen: false,
      selectedIndex: items.length > 0 ? Math.min(Math.max(0, currentIdx), items.length - 1) : 0,
    };
  }

  if (items.length === 0) {
    return { action: "noop", handled: false, selectedIndex: 0 };
  }

  if (lower === "j") {
    const nextIdx = (currentIdx + 1 + items.length) % items.length;
    return { action: "next", handled: true, selectedIndex: nextIdx, nextIndex: nextIdx };
  }
  if (lower === "k") {
    const prevIdx = (currentIdx - 1 + items.length) % items.length;
    return { action: "prev", handled: true, selectedIndex: prevIdx, nextIndex: prevIdx };
  }
  if (lower === "a") {
    const selected = items[Math.min(Math.max(0, currentIdx), items.length - 1)];
    const selectedStatus = String(selected?.status ?? "pending").toLowerCase();
    if (filter !== "pending" || selectedStatus !== "pending") {
      return { action: "noop", handled: false, selectedIndex: currentIdx };
    }
    return {
      action: "ratify",
      handled: true,
      selectedIndex: currentIdx,
      itemId: selected?.id ?? null,
    };
  }

  return { action: "noop", handled: false, selectedIndex: currentIdx };
}

export function computeTriageKpis(items: readonly Record<string, unknown>[]): Record<string, unknown> {
  const pendingCount = items.filter((i) => String(i.status ?? "pending").toLowerCase() === "pending").length;
  const ratifiedCount = items.filter((i) => String(i.status ?? "").toLowerCase() === "ratified").length;
  const inboxZero = pendingCount === 0;
  return {
    pendingCount,
    ratifiedCount,
    totalCount: items.length,
    inboxZero,
    tone: inboxZero ? "green" : "amber",
    statusLabel: inboxZero ? "ALL CLEAR" : "CHECKPOINTS",
  };
}

export function nextSelectedIndex(current: number, total: number, action: "next" | "prev"): number {
  if (total <= 0) return -1;
  if (action === "next") return Math.min(total - 1, current < 0 ? 0 : current + 1);
  return Math.max(0, current <= 0 ? 0 : current - 1);
}

export function isInboxZero(items: TriageItem[]): boolean {
  return items.every((i) => i.status !== "pending");
}
