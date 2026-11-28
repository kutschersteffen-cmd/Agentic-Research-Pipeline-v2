import { describe, it } from "node:test";
import assert from "node:assert/strict";

import * as clientOverlay from "../src/lib/clientOverlay.ts";
import * as issuerWarRoom from "../src/lib/issuerWarRoom.ts";
import * as policySimulator from "../src/lib/policySimulator.ts";
import * as portfolioMonitor from "../src/lib/portfolioMonitor.ts";
import * as queryCache from "../src/lib/queryCache.ts";
import * as selectionWorkbench from "../src/lib/selectionWorkbench.ts";
import * as stewardshipReporting from "../src/lib/stewardshipReporting.ts";
import * as triageInbox from "../src/lib/triageInbox.ts";

describe("StewardIQ frontend domain modules", () => {
  it("clientOverlay: mandate switching, holdings attribution, summary, counterfactual & RBAC", () => {
    const mandates: clientOverlay.MandateOption[] = [
      { mandate_id: "house", label: "House Policy", is_house: true, aum_eur: 1_000_000_000 },
      { mandate_id: "nordic", label: "Nordic Sovereign", is_house: false, aum_eur: 250_000_000 },
    ];
    assert.equal(clientOverlay.resolveActiveMandate(mandates, "nordic").mandate_id, "nordic");
    assert.equal(clientOverlay.resolveActiveMandate(mandates, "missing").mandate_id, "house");
    assert.equal(clientOverlay.switchMandate({ mandateId: "house" }, "nordic").activeMandate, "nordic");
    assert.ok(clientOverlay.formatMandateLabel(mandates[1]).includes("Nordic"));
    assert.equal(clientOverlay.canWriteClientException("viewer"), false);
    assert.equal(clientOverlay.canWriteClientException("analyst"), true);
    assert.equal(clientOverlay.isSupportedPacketType("uksc"), true);
    assert.equal(clientOverlay.isSupportedPacketType("other"), false);

    const holdings: clientOverlay.ClientHoldingRow[] = [
      {
        company_uuid: "c1",
        issuer_name: "RWE AG",
        exposure_eur: 10_000_000,
        held_as_of: "2026-09-30",
        has_active_engagement: true,
        has_exception: true,
      },
      {
        company_uuid: "c2",
        issuer_name: "Future Corp",
        exposure_eur: 5_000_000,
        held_as_of: "2026-12-31",
        has_active_engagement: false,
        has_exception: false,
      },
    ];
    const attributed = clientOverlay.attributeHoldingsAsOf(holdings, "2026-10-01");
    assert.equal(attributed.length, 1);
    const exceptions: clientOverlay.ClientExceptionRow[] = [
      {
        exception_id: "e1",
        client_id: "nordic",
        company_uuid: "c1",
        issuer_name: "RWE AG",
        exception_type: "escalation_override",
        house_step: "Step 1",
        client_step: "Step 2",
        decision: "adopt",
        decided_by: "approver_1",
      },
    ];
    const summary = clientOverlay.computeClientOverlaySummary(holdings, exceptions, "2026-10-01");
    assert.equal(summary.attributed_issuer_count, 1);
    assert.equal(summary.exception_count, 1);
    const cf = clientOverlay.computeCounterfactualAttribution([
      { metric: "SBTi Adoption", engagedPct: 68, controlPct: 41 },
    ]);
    assert.equal(cf[0].alphaPp, 27);
  });

  it("issuerWarRoom: coalition caps, ladder, R8 barriers, VOICE triad & E6 gate", () => {
    assert.equal(issuerWarRoom.COALITION_ROLE_CAPS["Passive Signatory"], 2);
    assert.equal(issuerWarRoom.normalizeCoalitionRole("passive signatory"), "Passive Signatory");
    assert.equal(issuerWarRoom.getCoalitionRoleCap("Passive Signatory"), 2);
    assert.equal(issuerWarRoom.getMaxAllowedInfluence("Lead Engager"), 5);
    assert.equal(issuerWarRoom.isInfluenceAllowedForRole("Passive Signatory", 4), false);
    assert.equal(issuerWarRoom.isInfluenceAllowedForRole("Lead Engager", 4), true);
    assert.equal(issuerWarRoom.canRemoveProgramme(["climate"], "climate").ok, false);
    assert.equal(issuerWarRoom.canRemoveProgramme(["climate", "nature"], "nature").ok, true);
    assert.equal(issuerWarRoom.formatEscalationLadder(2).length, issuerWarRoom.ESCALATION_LADDER_STEPS.length);
    assert.ok(issuerWarRoom.buildEscalationLadder(3));
    assert.equal(issuerWarRoom.formatBarrierCell("H", "High", "2024-01-01", "2026-11-28").isStale, true);
    assert.equal(issuerWarRoom.formatBarrierCell("L", "Medium").isLowFeasibility, true);
    assert.ok(issuerWarRoom.formatBarrierRating("H"));
    assert.ok(issuerWarRoom.evaluateBarrierStaleness("2024-01-01", "2026-11-28"));
    assert.ok(issuerWarRoom.buildWarRoomHeader({ issuer_name: "RWE AG", coverage_tier: "bilateral", current_escalation_step: 2 }));
    assert.ok(Array.isArray(issuerWarRoom.buildProgrammeChips({ programmes: ["climate"] })));

    const badVoice = issuerWarRoom.validateVoiceAssessment(
      {
        influence_level: 4,
        investor_described_outputs: "",
        verifiable_outcomes: "",
        external_confounders: "",
        supporting_artifact_ref: "",
        validation_status: "Not Required",
        assessed_by: "alice",
        validator_name: "alice",
      },
      "Passive Signatory",
    );
    assert.equal(badVoice.valid, false);
    assert.equal(issuerWarRoom.validateOutreachEmailGate("advocacy_pressure", "sent", "analyst").allowed, false);
    assert.equal(issuerWarRoom.validateOutreachEmailGate("advocacy_pressure", "sent", "approver", "bob").allowed, true);
    const cap = issuerWarRoom.normalizeZeroFormCapture({
      interaction_class: "Engagement",
      commitment_text: "Spoke with CFO about 2030 targets",
    });
    assert.ok(cap);
  });

  it("policySimulator: clamping, simulation, retired tier guard & activation four-eyes", () => {
    assert.ok(policySimulator.RETIRED_TIER_KEYS.includes("priority_bilateral"));
    const defaults = policySimulator.resetPolicyControls();
    assert.deepEqual(defaults, policySimulator.DEFAULT_POLICY_CONTROLS);
    const clamped = policySimulator.clampPolicyControls({
      bilateral_aum_threshold_eur: -10,
      stalled_sla_days: 500,
      walk_talk_gap_trigger: 150,
    });
    assert.equal(clamped.bilateral_aum_threshold_eur, 1_000_000);
    assert.equal(clamped.stalled_sla_days, 365);
    assert.equal(clamped.walk_talk_gap_trigger, 100);
    const simParams = policySimulator.resetSimulator();
    const issuers: policySimulator.PolicySimIssuer[] = [
      {
        company_uuid: "c1",
        issuer_name: "RWE AG",
        exposure_eur: 25_000_000,
        financed_emissions_ktco2e: 14.5,
        walk_talk_gap: 40,
        days_since_activity: 120,
      },
    ];
    const impact = policySimulator.simulatePolicyImpact(issuers, clamped);
    assert.equal(impact.currency, "EUR");
    assert.equal(impact.bilateral_count, 1);
    const sim2 = policySimulator.simulatePolicy(issuers, simParams);
    assert.ok(sim2);
    assert.equal(policySimulator.validatePolicyGraphTiers({ nodes: [{ content: { tier: "priority_bilateral" } }] }).valid, false);
    assert.equal(policySimulator.validatePolicyGraph({ nodes: [{ content: { tier: "bilateral" } }] }).valid, true);
    assert.equal(policySimulator.canActivatePolicy("alice", "bob", "approver").allowed, true);
    assert.equal(policySimulator.canActivatePolicy("alice", "alice", "approver").allowed, false);
  });

  it("portfolioMonitor: KPI, radar, heatmap, CSV, pinning & deep links", () => {
    assert.ok(portfolioMonitor.HOTSPOT_EUR_THRESHOLD > 0);
    assert.ok(portfolioMonitor.WATCH_EUR_THRESHOLD > 0);
    assert.ok(portfolioMonitor.HOTSPOT_RISK_THRESHOLD > 0);
    assert.ok(portfolioMonitor.WATCH_WALK_TALK_THRESHOLD > 0);
    const chartType: portfolioMonitor.ChartType = "bar";
    assert.equal(chartType, "bar");

    const rows: portfolioMonitor.MonitorIssuerRow[] = [
      {
        company_uuid: "c1",
        issuer_name: "Heidelberg Materials AG",
        sector: "Materials",
        region: "Europe",
        aggregated_eur: portfolioMonitor.HOTSPOT_EUR_THRESHOLD + 5_000_000,
        equity_eur: 100_000_000,
        fixed_income_eur: 10_000_000,
        portfolios_holding: 2,
        waci_tco2e_per_eur_m: 410,
        financed_emissions_ktco2e: 7.4,
        walk_talk_gap: 35,
        composite_risk_score: portfolioMonitor.HOTSPOT_RISK_THRESHOLD + 10,
        coverage_tier: "bilateral",
        is_critical_hotspot: true,
        programme_gaps: { climate: 88, nature: 45 },
      },
    ];
    assert.equal(portfolioMonitor.classifyIssuerStatus(rows[0]), "HOT-SPOT");
    assert.equal(portfolioMonitor.getProgrammeScore(rows[0], "climate"), 88);
    assert.equal(portfolioMonitor.computePortfolioKpis(rows).criticalHotspotsCount, 1);
    assert.equal(portfolioMonitor.searchRiskLedger(rows, "heidelberg").length, 1);
    assert.equal(portfolioMonitor.filterMonitorIssuers(rows, { sector: "Materials" }).length, 1);
    assert.equal(portfolioMonitor.rankByProgramme(rows, "climate").length, 1);
    assert.ok(portfolioMonitor.buildHeatmap(rows));
    assert.equal(portfolioMonitor.sortRiskLedger(rows, "aggregated_eur", "desc")[0].company_uuid, "c1");
    assert.ok(portfolioMonitor.exportRiskLedgerCsv(rows).includes("Heidelberg"));
    assert.ok(portfolioMonitor.buildWarRoomDeepLink("c1", "climate").includes("war-room"));
    assert.equal(portfolioMonitor.clearCrossFilter().crossFilter, null);
    const pinned = portfolioMonitor.pinVisual([], { id: "v1", title: "Hotspots", spec: { kind: "bar" } });
    assert.equal(pinned.length, 1);
    assert.equal(portfolioMonitor.unpinVisual(pinned, "v1").length, 0);
    assert.equal(portfolioMonitor.clearPinnedVisuals().length, 0);
  });

  it("queryCache: dedupes in-flight, caches hits, evicts failures & invalidates", async () => {
    queryCache.clearQueryCache();
    let calls = 0;
    const [a, b] = await Promise.all([
      queryCache.cachedQuery("k1", async () => {
        calls += 1;
        return 42;
      }),
      queryCache.cachedQuery("k1", async () => {
        calls += 1;
        return 99;
      }),
    ]);
    assert.equal(a, 42);
    assert.equal(b, 42);
    assert.equal(calls, 1);
    assert.equal(queryCache.queryCacheStats().cached, 1);
    queryCache.invalidateQuery("k");
    assert.equal(queryCache.queryCacheStats().cached, 0);

    const inst = queryCache.createQueryCache(5_000);
    await assert.rejects(() => inst.getOrFetch("bad", async () => { throw new Error("boom"); }));
    const ok = await inst.getOrFetch("bad", async () => "recovered");
    assert.equal(ok, "recovered");
    assert.equal(inst.stats().cached, 1);
    inst.invalidate("bad");
    inst.clear();
    assert.equal(inst.stats().cached, 0);
  });

  it("selectionWorkbench: filtering, GoRules drift, memos, conflicts, capacity & batch commit", () => {
    const actionType: selectionWorkbench.SelectionActionType = "INCLUDE";
    const coalition: selectionWorkbench.CoalitionRole = "Lead Engager";
    assert.equal(actionType, "INCLUDE");
    assert.equal(coalition, "Lead Engager");

    const candidate: selectionWorkbench.SelectionCandidate = {
      company_uuid: "c1",
      issuer_name: "RWE AG",
      sector: "Utilities",
      region: "Europe",
      exposure_eur: 20_000_000,
      composite_risk_score: 85,
      current_tier: "letter",
      proposed_tier: "bilateral",
      queue: "drifted_in",
      client_overlay_severity: 5,
      client_overlay_mandates: ["nordic"],
      client_overlay_conflicts: ["nordic: escalation_override"],
    };
    assert.equal(selectionWorkbench.filterCandidates([candidate], { queue: "drifted_in" }).length, 1);
    assert.equal(selectionWorkbench.filterSelectionQueue([candidate], { queue: "drifted_in" }).length, 1);
    assert.ok(selectionWorkbench.buildDecisionMemo(candidate as unknown as Record<string, unknown>, { tier: "bilateral" }).includes("RWE"));
    const actions: selectionWorkbench.SelectionProgrammeAction[] = [{ programme_id: "climate", action: "INCLUDE" }];
    assert.ok(selectionWorkbench.buildDeterministicMemo(candidate, "bilateral", actions).length > 0);

    const staged: selectionWorkbench.StagedDecision = {
      company_uuid: "c1",
      issuer_name: "RWE AG",
      proposed_tier: "bilateral",
      actions,
      rationale_memo: "High financed emissions exposure",
      memo_dirty: false,
      coalition_role: "Lead Engager",
    };
    assert.ok(selectionWorkbench.regenerateRationaleMemo(candidate, staged).length > 0);
    const updated = selectionWorkbench.updateSelectionDraft({ action: "INCLUDE", tier: "bilateral", memoDirty: true, memo: "Custom" }, { tier: "letter" });
    assert.equal(updated.memo, "Custom");
    assert.ok(selectionWorkbench.regenerateDecisionMemo(updated, candidate as unknown as Record<string, unknown>).memoDirty === false);
    const proposed = selectionWorkbench.applyGoRulesProposal(candidate, { tier: "bilateral" });
    assert.equal(proposed.proposed_tier, "bilateral");
    assert.equal(selectionWorkbench.detectOverlayConflict(candidate).hasConflict, true);
    assert.ok(
      selectionWorkbench.detectOverlayConflicts(candidate as unknown as Record<string, unknown>, {
        actions: [{ programme_id: "norm_violations", action: "TERMINATE" }],
      }).length >= 1,
    );
    assert.equal(selectionWorkbench.requiresFourEyes(staged), true);
    assert.equal(selectionWorkbench.validateStagedDecision(staged).valid, true);
    assert.equal(selectionWorkbench.validateSelectionDraft({ action: "TERMINATE", exit_reason_code: "" }).valid, false);
    assert.equal(selectionWorkbench.canCommitStagedBatch([staged]), true);
    assert.ok(selectionWorkbench.commitStagedBatch({ staged: [staged], committed: [] }));
    const capBudget: selectionWorkbench.CapacityBudget = { bilateralMax: 10, bilateralCurrent: 5, collaborativeMax: 20, collaborativeCurrent: 10 };
    assert.ok(selectionWorkbench.computeCapacityDelta(capBudget, [candidate], [staged]));
    assert.ok(selectionWorkbench.computeCapacityProjection([staged], capBudget));
    assert.ok(selectionWorkbench.buildBatchCommitPayload([staged]));
    assert.ok(selectionWorkbench.promoteToSmartObjective({ issuer_name: "RWE AG", theme: "climate" }));
  });

  it("stewardshipReporting: Layer A masking/52-53 cols, CSV, KPIs, E8 style gate & Layer B markdown", () => {
    assert.ok(stewardshipReporting.LAYER_B_FRAMEWORKS.includes("fir_voice"));
    assert.ok(stewardshipReporting.LAYER_B_TOGGLES.length >= 1);
    const row: stewardshipReporting.LayerARow = {
      engagement_id: "e1",
      objective_id: "o1",
      issuer_name: "RWE AG",
      interaction_class: "Engagement",
      voice_eligible: true,
      validation_status: "Pending Review",
      proposed_influence_level: 4,
      influence_level: 4,
      influence_rationale: "Secret rationale",
      voice_derivation_formula: "raw",
      derived_voice_category: "Substantial",
    };
    const masked = stewardshipReporting.maskExternalVoiceRow(row);
    assert.equal(masked.influence_rationale, stewardshipReporting.HELD_RATIONALE_MASK);
    assert.equal(masked.voice_derivation_formula, stewardshipReporting.HELD_FORMULA_MASK);
    assert.ok(stewardshipReporting.buildDerivationProof(row, "external"));
    assert.ok(stewardshipReporting.buildDerivationProof(row, "internal_audit"));
    assert.equal(stewardshipReporting.LAYER_A_EXTERNAL_52_COLS.length, 52);
    assert.equal(stewardshipReporting.LAYER_A_INTERNAL_53_COLS.length, 53);
    assert.ok(stewardshipReporting.deriveVoiceCategory(row as unknown as Record<string, unknown>).length > 0);
    assert.ok(stewardshipReporting.projectLayerARow(row as unknown as Record<string, unknown>, "external"));
    assert.ok(stewardshipReporting.maskLayerARow(row as unknown as Record<string, unknown>, "internal_audit"));
    assert.equal(stewardshipReporting.filterLayerARows([row as unknown as Record<string, unknown>], {}).length, 1);
    assert.ok(stewardshipReporting.exportLayerACsv([row as unknown as Record<string, unknown>], "external").includes("RWE"));
    assert.ok(stewardshipReporting.computeVoiceKpis([row as unknown as Record<string, unknown>]));
    assert.equal(stewardshipReporting.canRenderInlineApproval("internal_audit", "approver"), true);
    assert.equal(stewardshipReporting.canRenderInlineApproval("external", "approver"), false);
    assert.equal(
      stewardshipReporting.canShowInlineApprove({ role: "approver", audience: "internal_audit", validationStatus: "Pending Review" }),
      true,
    );

    const e8 = stewardshipReporting.runE8StyleCheck("Our engagement forced the company to guarantee net zero.");
    assert.equal(e8.status, "flagged");
    const blocked = stewardshipReporting.canRatifyLayerB(e8.status, "approver");
    assert.equal(typeof blocked === "boolean" ? blocked : blocked.allowed, false);
    const allowed = stewardshipReporting.canRatifyLayerB("clean", "approver");
    assert.equal(typeof allowed === "boolean" ? allowed : allowed.allowed, true);
    assert.ok(!stewardshipReporting.anonymiseBrief("RWE AG committed to exit coal.", { issuerName: "RWE AG" }).includes("RWE AG"));
    assert.ok(!stewardshipReporting.anonymiseNarrative("RWE AG committed to exit coal.", [{ name: "RWE AG" }]).includes("RWE AG"));
    assert.ok(
      stewardshipReporting
        .renderLayerBMarkdown({ framework: "fir_voice", issuer: { issuerName: "RWE AG" }, voiceRow: row })
        .includes("RWE AG"),
    );
  });

  it("triageInbox: filters, RBAC ratification, keyboard shortcuts, KPIs & inbox zero", () => {
    const items: triageInbox.TriageItem[] = [
      {
        id: "v:1",
        category: "proxy_conflict_shield",
        status: "pending",
        title: "Validate L4 claim",
        issuer_name: "RWE AG",
        proposed_by: "alice",
        is_proxy_related: true,
        requires_approver: true,
      },
    ];
    assert.equal(triageInbox.filterTriageItems(items, { status: "pending", proxyOnly: true }).length, 1);
    assert.equal(triageInbox.canRatifyTriageItem(items[0], "bob", "approver").allowed, true);
    assert.equal(triageInbox.canRatifyTriageItem(items[0], "alice", "approver").allowed, false);
    assert.equal(triageInbox.resolveTriageShortcut("j", "DIV", "pending"), "next");
    assert.equal(triageInbox.resolveTriageShortcut("k", "DIV", "pending"), "prev");
    assert.equal(triageInbox.resolveTriageShortcut("a", "DIV", "pending"), "ratify");
    assert.equal(triageInbox.resolveTriageShortcut("Escape", "DIV", "pending"), "close_drawer");
    assert.ok(triageInbox.handleTriageShortcut({ key: "j", target: { tagName: "DIV" } }, { items, selectedIndex: 0, filter: "pending" }));
    assert.equal(triageInbox.nextSelectedIndex(0, 3, "next"), 1);
    assert.equal(triageInbox.isInboxZero(items), false);
    assert.equal(triageInbox.isInboxZero([]), true);
    assert.ok(triageInbox.computeTriageKpis(items));
  });
});
