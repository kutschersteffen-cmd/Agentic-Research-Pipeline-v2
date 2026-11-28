/**
 * Pure-logic helpers for StewardIQ Workspace 6: Client Overlay & Mandate Switcher (Feature F29).
 * Enforces Rule R5 (EUR-only) and Rule R6 (House Truth + Client Overlay, zero duplication).
 */

import { formatEur } from "./portfolioMonitor.ts";

export type RegulatoryPacketType = "uksc" | "srd2" | "sfdr";

export const SUPPORTED_PACKET_TYPES: readonly RegulatoryPacketType[] = ["uksc", "srd2", "sfdr"];

export type MandateOption = {
  mandate_id: string;
  label: string;
  kind: "house" | "client";
  aum_eur: number;
};

export type ClientHoldingRow = {
  company_uuid: string;
  issuer_name: string;
  exposure_eur: number;
  held_as_of: string;
  divested_at?: string | null;
  house_case_id?: string | null;
};

export type ClientExceptionRow = {
  exception_id: string;
  client_id: string;
  company_uuid: string;
  kind: "tier_higher" | "tier_lower" | "escalation_higher" | "vote_expectation_differs" | "vote_inconsistent" | string;
  status: "open" | "acknowledged" | "resolved" | "dismissed" | "pending" | "active" | "expired" | string;
  counterfactual_delta_eur?: number;
  note?: string;
};

export type ClientOverlaySummary = {
  currency: "EUR";
  mandate_aum_eur: number;
  attributed_issuer_count: number;
  exception_count: number;
  open_exception_count: number;
  counterfactual_alpha_eur: number;
  house_coverage_pct: number;
  houseTruthReusePct: number;
  house_truth_reuse_pct: number;
  formatted_aum_eur: string;
  formatted_counterfactual_eur: string;
};

export function attributeHoldingsAsOf(holdings: ClientHoldingRow[], asOfDate: string): ClientHoldingRow[] {
  return holdings.filter((h) => {
    if (h.held_as_of > asOfDate) return false;
    if (h.divested_at && h.divested_at <= asOfDate) return false;
    return h.exposure_eur > 0;
  });
}

export function computeClientOverlaySummary(
  holdings: readonly (ClientHoldingRow | Record<string, unknown>)[],
  exceptions: readonly (ClientExceptionRow | Record<string, unknown>)[],
  asOfDate?: string,
): ClientOverlaySummary {
  const rows = holdings as Record<string, unknown>[];
  const exRows = exceptions as Record<string, unknown>[];
  const activeHoldings = asOfDate
    ? rows.filter((h) => {
        const held = String(h.held_as_of ?? "");
        const divested = h.divested_at ? String(h.divested_at) : null;
        if (held && held > asOfDate) return false;
        if (divested && divested <= asOfDate) return false;
        return Number(h.exposure_eur ?? h.exposureEur ?? 1) > 0;
      })
    : rows;

  const totalAum = activeHoldings.reduce((s, h) => {
    const v = Number(h.exposure_eur ?? h.exposureEur ?? 0);
    return s + (Number.isFinite(v) ? v : 0);
  }, 0);
  const coveredAum = activeHoldings
    .filter((h) => Boolean(h.house_case_id ?? h.caseId ?? h.case_id))
    .reduce((s, h) => {
      const v = Number(h.exposure_eur ?? h.exposureEur ?? 0);
      return s + (Number.isFinite(v) ? v : 0);
    }, 0);
  const counterfactual = exRows.reduce((s, e) => {
    const v = Number(e.counterfactual_delta_eur ?? e.counterfactualDeltaEur ?? 0);
    return s + (Number.isFinite(v) ? v : 0);
  }, 0);
  const openCount = exRows.filter((e) => {
    const st = String(e.status ?? "open").toLowerCase();
    return st === "open" || st === "pending" || st === "active";
  }).length;

  const totalEngagements = activeHoldings.length;
  const overriddenCases = new Set(
    exRows
      .map((e) => String(e.caseId ?? e.case_id ?? e.company_uuid ?? e.companyUuid ?? e.exception_id ?? ""))
      .filter(Boolean),
  );
  const exceptionCount = exRows.length;
  const effectiveOverrides = overriddenCases.size > 0 ? Math.min(totalEngagements, overriddenCases.size) : Math.min(totalEngagements, exceptionCount);
  const reusePct =
    totalEngagements > 0
      ? Math.max(0, Math.min(100, Math.round(((totalEngagements - effectiveOverrides) / totalEngagements) * 10000) / 100))
      : 100;

  const roundedAum = Math.round(totalAum * 100) / 100;
  const roundedCf = Math.round(counterfactual * 100) / 100;
  return {
    currency: "EUR",
    mandate_aum_eur: roundedAum,
    attributed_issuer_count: activeHoldings.length,
    exception_count: exceptionCount,
    open_exception_count: openCount,
    counterfactual_alpha_eur: roundedCf,
    house_coverage_pct: totalAum > 0 ? Math.round((coveredAum / totalAum) * 10000) / 100 : 0,
    houseTruthReusePct: reusePct,
    house_truth_reuse_pct: reusePct,
    formatted_aum_eur: formatEur(roundedAum),
    formatted_counterfactual_eur: formatEur(roundedCf),
  };
}

export function switchMandate(
  state: Record<string, unknown>,
  mandateId: string,
): Record<string, unknown> {
  const id = (mandateId || "house").trim().toLowerCase();
  const isOverlay = id !== "house" && id !== "";
  return {
    ...state,
    mandateId: id || "house",
    activeMandate: id || "house",
    isClientOverlay: isOverlay,
    showOverlayDot: isOverlay,
  };
}

export function computeCounterfactualAttribution(
  metrics: readonly { metric: string; engagedPct: number; controlPct: number }[],
): { metric: string; engagedPct: number; controlPct: number; alphaPp: number; alpha_pp: number }[] {
  return metrics.map((m) => {
    const engaged = Number.isFinite(m.engagedPct) ? m.engagedPct : 0;
    const control = Number.isFinite(m.controlPct) ? m.controlPct : 0;
    const alpha = Math.round((engaged - control) * 100) / 100;
    return {
      metric: m.metric,
      engagedPct: engaged,
      controlPct: control,
      alphaPp: alpha,
      alpha_pp: alpha,
    };
  });
}

export function formatMandateLabel(mandate: Record<string, unknown>): string {
  const name = String(mandate.name ?? mandate.label ?? mandate.id ?? mandate.mandate_id ?? "House Truth");
  const aum = Number(mandate.aumEur ?? mandate.aum_eur ?? 0);
  return `${name} (${formatEur(Number.isFinite(aum) ? aum : 0)})`;
}

export function canWriteClientException(role: "viewer" | "analyst" | "approver"): boolean {
  return role === "analyst" || role === "approver";
}

export function isSupportedPacketType(packetType: string): packetType is RegulatoryPacketType {
  return (SUPPORTED_PACKET_TYPES as readonly string[]).includes(packetType.toLowerCase());
}

export function resolveActiveMandate(mandates: MandateOption[], selectedId: string | null): MandateOption {
  if (selectedId) {
    const found = mandates.find((m) => m.mandate_id === selectedId);
    if (found) return found;
  }
  return mandates.find((m) => m.kind === "house") ?? { mandate_id: "house", label: "House Truth", kind: "house", aum_eur: 0 };
}
