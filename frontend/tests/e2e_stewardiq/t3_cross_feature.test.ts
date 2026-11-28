import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { redirectHash } from "../../src/lib/nav.ts";
import { workspaceOfRoute } from "../../src/lib/processes.ts";
import {
  SAMPLE_JDM_COVERAGE_GRAPH,
  SAMPLE_JDM_V25_GRAPH,
  SPOTLIGHT_ISSUERS,
  assertBarrierPolarityR8,
  assertEscalationWarningState,
  assertNoHeldScoreLeakage,
  assertStrictEurOnly,
  loadZenWasmInNode,
  requireLibModule,
  resolveExport,
  stringifyBarrierOutput,
} from "./helpers.ts";

describe("Tier 3 — Cross-Workspace Frontend Integration Matrix", () => {
  test("T3-FE-01: Mandate Switcher (nordic) propagates across Triage, Monitor, Selection & Reporting", async () => {
    const overlayMod = await requireLibModule("clientOverlay.ts");
    const triageMod = await requireLibModule("triageInbox.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");
    const monitorMod = await requireLibModule("portfolioMonitor.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const switchMandate = resolveExport<(state: Record<string, unknown>, id: string) => Record<string, unknown>>(
      overlayMod,
      ["switchMandate", "selectMandate", "applyMandateSelection", "createMandateState"],
      "clientOverlay.switchMandate",
    );
    const filterTriage = resolveExport<(items: readonly unknown[], opts: Record<string, unknown>) => unknown[]>(
      triageMod,
      ["filterTriageItems", "filterTriageQueue", "selectVisibleTriageItems"],
      "triageInbox.filterTriageItems",
    );
    const detectConflicts = resolveExport<(issuer: Record<string, unknown>, draft: Record<string, unknown>) => unknown[]>(
      selectionMod,
      ["detectOverlayConflicts", "checkOverlayConflicts", "evaluateOverlayConflicts"],
      "selectionWorkbench.detectOverlayConflicts",
    );
    const computeMonitorKpis = resolveExport<(issuers: readonly unknown[], opts?: Record<string, unknown>) => Record<string, unknown>>(
      monitorMod,
      ["computePortfolioKpis", "computeKpis", "aggregateKpis", "calculateMonitorKpis"],
      "portfolioMonitor.computePortfolioKpis",
    );
    const filterLayerA = resolveExport<(rows: readonly Record<string, unknown>[], opts: Record<string, unknown>) => Record<string, unknown>[]>(
      reportMod,
      ["filterLayerARows", "selectLayerARows", "buildLayerALedger"],
      "stewardshipReporting.filterLayerARows",
    );

    const nordicState = switchMandate({}, "nordic");
    assert.equal(Boolean(nordicState.isClientOverlay ?? nordicState.showOverlayDot), true);

    const nordicTriage = filterTriage(
      [
        { id: "t-1", status: "pending", companyUuid: SPOTLIGHT_ISSUERS[4].companyUuid, mandateIds: ["nordic"], clientException: "30d SLA" },
        { id: "t-2", status: "pending", companyUuid: SPOTLIGHT_ISSUERS[3].companyUuid, mandateIds: ["ukdb"] },
      ],
      { status: "pending", mandateId: "nordic" },
    );
    assert.equal(nordicTriage.length, 1, "Triage must scope strictly to active nordic mandate");

    const conflicts = detectConflicts(SPOTLIGHT_ISSUERS[4], {
      mandateId: "nordic",
      actions: { norm_violations: "TERMINATE" },
    });
    assert.ok(conflicts.length >= 1, "Terminating Glencore Norm Violations (5/5) under nordic must trigger conflict alert");

    const monitorKpis = computeMonitorKpis(SPOTLIGHT_ISSUERS.slice(0, 4), { mandateId: "nordic" });
    assertStrictEurOnly(monitorKpis, { label: "T3-FE-01 nordic Monitor KPIs" });

    const layerA = filterLayerA(
      [
        { case_id: "c-glen", company_id: SPOTLIGHT_ISSUERS[4].companyUuid, voice_eligible: true, mandate_ids: ["nordic"] },
        { case_id: "c-enr", company_id: SPOTLIGHT_ISSUERS[3].companyUuid, voice_eligible: true, mandate_ids: ["ukdb"] },
      ],
      { audience: "external", mandateId: "nordic" },
    );
    assert.equal(layerA.length, 1, "Layer A must scope strictly to nordic held issuers");
  });

  test("T3-FE-02: Policy Simulator publish (GoRules ZEN 2.0.2 WASM v2.5-rc1) recomputes Selection Workbench drift", async () => {
    const zen = await loadZenWasmInNode();
    const policyMod = await requireLibModule("policySimulator.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");

    const simulate = resolveExport<(issuers: readonly unknown[], params: Record<string, unknown>) => Record<string, unknown>>(
      policyMod,
      ["simulatePolicy", "runPolicySimulation", "evaluatePolicyWhatIf"],
      "policySimulator.simulatePolicy",
    );
    const filterQueue = resolveExport<(issuers: readonly unknown[], opts: Record<string, unknown>) => unknown[]>(
      selectionMod,
      ["filterSelectionQueue", "filterCandidates", "filterUniverseByQueue", "screenCandidates"],
      "selectionWorkbench.filterSelectionQueue",
    );

    const hei = SPOTLIGHT_ISSUERS[2]; // Heidelberg Materials: €62M, composite 74, greenCapex 21%, currently "letter"
    const v24Res = await zen.evaluate(SAMPLE_JDM_COVERAGE_GRAPH, {
      exposure_eur_m: hei.aggregatedEur / 1_000_000,
      composite_risk: hei.compositeRisk,
      walk_talk_gap: hei.walkTalkGap,
      escalation_step: hei.escalationStep,
    });
    const v25Res = await zen.evaluate(SAMPLE_JDM_V25_GRAPH, {
      exposure_eur_m: hei.aggregatedEur / 1_000_000,
      composite_risk: hei.compositeRisk,
      green_capex_pct: hei.greenCapexPct,
      escalation_step: hei.escalationStep,
    });
    assert.equal(v24Res.tier, "letter", "v2.4 must classify Heidelberg Materials (€62M) as letter");
    assert.equal(v25Res.tier, "bilateral", "v2.5-rc1 (€50M + CapEx gate) must promote Heidelberg Materials to bilateral");

    const sim = simulate(SPOTLIGHT_ISSUERS, { aum: 50, sla: 45, gap: 15, chairRule: true, capexRule: true });
    assert.ok(Number(sim.tiersFlipped ?? sim.tiers_flipped ?? 0) >= 1);

    const driftedUniverse = SPOTLIGHT_ISSUERS.map((issuer) =>
      issuer.companyUuid === hei.companyUuid
        ? { ...issuer, recommendedTier: String(v25Res.tier), isDrifted: issuer.tier !== String(v25Res.tier) }
        : { ...issuer, recommendedTier: issuer.tier, isDrifted: false },
    );
    const drifted = filterQueue(driftedUniverse, { queue: "drifted", minEur: 0, minGap: 0 });
    assert.equal(drifted.length, 1, "Selection Workbench drifted queue must surface newly promoted Heidelberg Materials");
  });

  test("T3-FE-03: Portfolio Monitor Hot-Spot -> War-Room Programme Drawer & R8 Barriers -> Selection Conflict Guard", async () => {
    const monitorMod = await requireLibModule("portfolioMonitor.ts");
    const warRoomMod = await requireLibModule("issuerWarRoom.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");

    const classify = resolveExport<(issuer: Record<string, unknown>) => string>(
      monitorMod,
      ["classifyIssuerStatus", "classifyHotspotStatus", "classifyBubbleStatus"],
      "portfolioMonitor.classifyIssuerStatus",
    );
    const formatBarrier = resolveExport<(rating: "H" | "M" | "L", region: string, pillar: string) => unknown>(
      warRoomMod,
      ["formatBarrierRating", "formatTransitionBarrier", "describeBarrierRating", "getBarrierPolarityLabel"],
      "issuerWarRoom.formatBarrierRating",
    );
    const detectConflicts = resolveExport<(issuer: Record<string, unknown>, draft: Record<string, unknown>) => unknown[]>(
      selectionMod,
      ["detectOverlayConflicts", "checkOverlayConflicts", "evaluateOverlayConflicts"],
      "selectionWorkbench.detectOverlayConflicts",
    );

    const tte = SPOTLIGHT_ISSUERS[1]; // TotalEnergies: €188M, composite 86, EU barrier L
    assert.equal(classify(tte), "HOT-SPOT");

    const euLabel = stringifyBarrierOutput(formatBarrier(tte.barriers.EU, "EU", "Regulation"));
    assertBarrierPolarityR8("L", euLabel);

    const conflicts = detectConflicts(tte, { actions: { climate: "TERMINATE" } });
    assert.ok(conflicts.length >= 1, "Terminating climate on a Critical Hot-Spot must trigger overlay conflict guard");
  });

  test("T3-FE-04: Legacy #/portfolio-monitoring/alerts redirect -> Portfolio Monitor -> War-Room deep-link", async () => {
    const monitorMod = await requireLibModule("portfolioMonitor.ts");
    const buildWarRoomHref = resolveExport<(companyUuid: string, programmeId?: string) => string>(
      monitorMod,
      ["buildWarRoomDeepLink", "buildIssuerWarRoomHref", "issuerWarRoomLink"],
      "portfolioMonitor War-Room deep-link builder",
    );

    const redirected = redirectHash("#/portfolio-monitoring/alerts");
    assert.ok(redirected !== null && /monitor/i.test(redirected), "Legacy alerts hash must redirect to Portfolio Monitor");
    assert.equal(redirectHash(redirected), null, "Redirected Portfolio Monitor hash must be terminal (no loop)");

    const deepLink = buildWarRoomHref(SPOTLIGHT_ISSUERS[0].companyUuid, "nature");
    assert.ok(deepLink.includes(SPOTLIGHT_ISSUERS[0].companyUuid), "War-Room deep-link must carry canonical company UUID");
    assert.equal(workspaceOfRoute(deepLink), "stewardiq", "War-Room deep-link must belong to StewardIQ workspace");
  });

  test("T3-FE-05: War-Room 3-Part Triad + L4 approval -> Layer A unmasking & Layer B .md export", async () => {
    const warRoomMod = await requireLibModule("issuerWarRoom.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const validateRoleCap = resolveExport<(role: string, level: number) => boolean>(
      warRoomMod,
      ["isInfluenceAllowedForRole", "validateCoalitionRoleCap", "checkRoleCap"],
      "issuerWarRoom.validateCoalitionRoleCap",
    );
    const maskRow = resolveExport<(row: Record<string, unknown>, audience: "external" | "internal_audit") => Record<string, unknown>>(
      reportMod,
      ["projectLayerARow", "maskLayerARow", "formatLayerARow"],
      "stewardshipReporting.projectLayerARow",
    );
    const renderMd = resolveExport<(opts: Record<string, unknown>) => string>(
      reportMod,
      ["renderLayerBMarkdown", "buildLayerBMarkdown", "generateLayerBNarrative"],
      "stewardshipReporting.renderLayerBMarkdown",
    );

    assert.equal(validateRoleCap("Lead Engager", 4), true);

    const baseAssessment = {
      case_id: "case-rwe-1",
      issuer_name: "RWE AG",
      interaction_class: "Engagement",
      voice_eligible: true,
      ambition_level: "Strategic",
      influence_level: 4,
      proposed_influence_level: 4,
      triad_investor_outputs: "Four 1-on-1 Board sessions on lignite phase-out CapEx",
      triad_company_acknowledgment: "Chair cited institutional shareholder feedback in FY25 AGM",
      triad_verifiable_outcomes: "Published ring-fenced transition CapEx schedule",
      external_confounders: "German Coal Exit Act & EU ETS carbon price",
      influence_rationale: "Proposed L4 based on verified CapEx commitment",
      sec_npx_accessions: "0001021408-24-004974",
    };

    const beforeApproval = maskRow({ ...baseAssessment, validation_status: "Pending Review" }, "external");
    assert.equal(beforeApproval.reportable_influence_level ?? null, null);
    assert.equal("proposed_influence_level" in beforeApproval, false, "External unapproved row must omit proposed_influence_level");
    assertNoHeldScoreLeakage(JSON.stringify(beforeApproval), 4);

    const afterApproval = maskRow({ ...baseAssessment, validation_status: "Approved", validator_name: "approver_2" }, "external");
    assert.equal(afterApproval.reportable_influence_level, 4);
    assert.equal(afterApproval.derived_voice_category, "Transformation");

    const md = renderMd({
      framework: "fir_voice",
      audience: "external",
      issuer: SPOTLIGHT_ISSUERS[0],
      includeVoting: true,
      includeEvidenceTriad: true,
      voiceRow: afterApproval,
    });
    assert.match(md, /Transformation/i);
    assert.match(md, /0001021408-24-004974/);
    assertStrictEurOnly(md, { label: "T3-FE-05 Layer B markdown" });
  });

  test("T3-FE-06: Triage primary ratification updates War-Room escalation step & audit log toward Inbox Zero", async () => {
    const triageMod = await requireLibModule("triageInbox.ts");
    const warRoomMod = await requireLibModule("issuerWarRoom.ts");

    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      triageMod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "triageInbox.handleTriageShortcut",
    );
    const computeKpis = resolveExport<(items: readonly unknown[]) => Record<string, unknown>>(
      triageMod,
      ["computeTriageKpis", "getInboxZeroState", "buildTriageKpis"],
      "triageInbox.computeTriageKpis",
    );
    const buildLadder = resolveExport<(step: number) => Record<string, unknown>>(
      warRoomMod,
      ["buildEscalationLadder", "formatEscalationLadder", "getEscalationStepState"],
      "issuerWarRoom.buildEscalationLadder",
    );

    const item = { id: "t-broken-1", status: "pending", category: "Broken Commitment", fromStep: 2, toStep: 3 };
    const dispatched = handleKey({ key: "a", target: { tagName: "BODY" } }, { items: [item], selectedIndex: 0, filter: "pending" });
    assert.match(JSON.stringify(dispatched), /ratify|primary|t-broken-1/i);

    const ladderStep3 = buildLadder(3);
    assertEscalationWarningState(ladderStep3, "T3-FE-06 step 3");

    const kpiAfter = computeKpis([{ ...item, status: "ratified" }]);
    assert.match(JSON.stringify(kpiAfter), /green|clear|success/i);
  });

  test("T3-FE-07: Client Overlay (ukdb) x Layer A Client Scope x Layer B E8 Style Gate & Anonymisation", async () => {
    const overlayMod = await requireLibModule("clientOverlay.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const computeAlpha = resolveExport<
      (metrics: readonly { metric: string; engagedPct: number; controlPct: number }[]) => Record<string, unknown>[]
    >(
      overlayMod,
      ["computeCounterfactualAttribution", "computeCounterfactualAlpha", "buildCounterfactualSeries"],
      "clientOverlay.computeCounterfactualAttribution",
    );
    const canRatify = resolveExport<(flags: readonly unknown[], role: string) => boolean>(
      reportMod,
      ["canRatifyLayerB", "canRatifyNarrative", "isLayerBRatifiable"],
      "stewardshipReporting.canRatifyLayerB",
    );
    const anonymise = resolveExport<
      (text: string, issuer: { issuerName: string; ticker: string; lei: string; isin: string }, alias?: string) => string
    >(
      reportMod,
      ["anonymiseBrief", "anonymiseNarrative", "redactIssuerIdentity"],
      "stewardshipReporting.anonymiseBrief",
    );

    const alpha = computeAlpha([{ metric: "Transition Plan Credibility", engagedPct: 74, controlPct: 48 }]);
    assert.equal(Number(alpha[0].alphaPp ?? alpha[0].alpha_pp), 26);

    assert.equal(canRatify([{ category: "overclaiming", phrase: "forced management to guarantee" }], "approver"), false);
    assert.equal(canRatify([], "approver"), true);

    const rwe = SPOTLIGHT_ISSUERS[0];
    const cleanText = `UKSC PDCA review for ${rwe.issuerName} (${rwe.isin}, LEI ${rwe.lei}): +26pp vs peer control.`;
    const anon = anonymise(cleanText, rwe, "European Power Utility A");
    assert.equal(anon.includes(rwe.issuerName), false);
    assert.equal(anon.includes(rwe.isin), false);
    assert.equal(anon.includes(rwe.lei), false);
  });

  test("T3-FE-08: Coalition Role Cap (Passive Signatory) & Dialogue Exclusion across War-Room x Layer A", async () => {
    const warRoomMod = await requireLibModule("issuerWarRoom.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const validateRoleCap = resolveExport<(role: string, level: number) => boolean>(
      warRoomMod,
      ["isInfluenceAllowedForRole", "validateCoalitionRoleCap", "checkRoleCap"],
      "issuerWarRoom.validateCoalitionRoleCap",
    );
    const filterLayerA = resolveExport<(rows: readonly Record<string, unknown>[], opts: Record<string, unknown>) => Record<string, unknown>[]>(
      reportMod,
      ["filterLayerARows", "selectLayerARows", "buildLayerALedger"],
      "stewardshipReporting.filterLayerARows",
    );
    const deriveCategory = resolveExport<(row: Record<string, unknown>) => string>(
      reportMod,
      ["deriveVoiceCategory", "computeDerivedVoiceCategory"],
      "stewardshipReporting.deriveVoiceCategory",
    );

    assert.equal(validateRoleCap("Passive Signatory", 3), false);
    assert.equal(validateRoleCap("Passive Signatory", 2), true);

    const passiveRow = {
      case_id: "c-glen",
      interaction_class: "Engagement",
      voice_eligible: true,
      coalition_role: "Passive Signatory",
      influence_level: 2,
      validation_status: "Not Required",
    };
    const dialogueRow = {
      case_id: "c-veloce",
      interaction_class: "Dialogue",
      voice_eligible: false,
      coalition_role: "N/A (Individual)",
      influence_level: null,
      validation_status: "Unscored",
    };

    assert.equal(deriveCategory(passiveRow), "Signal");
    assert.equal(deriveCategory(dialogueRow), "N/A (Dialogue)");

    const ext = filterLayerA([passiveRow, dialogueRow], { audience: "external", includeDialogues: true });
    assert.equal(ext.length, 1);
    assert.equal(ext[0].case_id, "c-glen");

    const internal = filterLayerA([passiveRow, dialogueRow], { audience: "internal_audit", includeDialogues: true });
    assert.equal(internal.length, 2);
  });
});
