import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  CANONICAL_LAYER_A_EXTERNAL_52_COLS,
  CANONICAL_LAYER_A_INTERNAL_53_COLS,
  E8_BLOCKLIST_TEST_PHRASES,
  SAMPLE_JDM_COVERAGE_GRAPH,
  SAMPLE_JDM_V25_GRAPH,
  SPOTLIGHT_ISSUERS,
  assertBarrierPolarityR8,
  assertEscalationWarningState,
  assertNoHeldScoreLeakage,
  assertStrictEurOnly,
  loadPackageVersions,
  loadZenWasmInNode,
  parseCsvLine,
  requireLibModule,
  resolveExport,
  stringifyBarrierOutput,
} from "./helpers.ts";

describe("Tier 4 — Real-World Institutional Multi-Workspace Frontend Scenarios (T4-01..T4-05)", () => {
  test("T4-FE-01: Full Quarterly Climate Hot-Spot Cycle (Monitor -> Selection -> Triage -> War-Room -> Dual-Layer Reporting & E8 Gate)", async () => {
    const monitorMod = await requireLibModule("portfolioMonitor.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");
    const triageMod = await requireLibModule("triageInbox.ts");
    const warRoomMod = await requireLibModule("issuerWarRoom.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const rwe = SPOTLIGHT_ISSUERS[0];

    // 1. Portfolio Monitor surfaces RWE AG as Critical Climate Hot-Spot strictly in EUR
    const classify = resolveExport<(issuer: Record<string, unknown>) => string>(
      monitorMod,
      ["classifyIssuerStatus", "classifyHotspotStatus", "classifyBubbleStatus"],
      "portfolioMonitor.classifyIssuerStatus",
    );
    const computeMonitorKpis = resolveExport<(issuers: readonly unknown[]) => Record<string, unknown>>(
      monitorMod,
      ["computePortfolioKpis", "computeKpis", "aggregateKpis", "calculateMonitorKpis"],
      "portfolioMonitor.computePortfolioKpis",
    );
    assert.equal(classify(rwe), "HOT-SPOT");
    assertStrictEurOnly(computeMonitorKpis(SPOTLIGHT_ISSUERS), { label: "T4-FE-01 Monitor KPIs" });

    // 2. Selection Workbench stages Bilateral INCLUDE (Nature), checks Four-Eyes & commits SMART objectives
    const requiresFourEyes = resolveExport<(draft: Record<string, unknown>) => boolean>(
      selectionMod,
      ["requiresFourEyes", "isFourEyesRequired", "classifyFourEyes"],
      "selectionWorkbench.requiresFourEyes",
    );
    const commitBatch = resolveExport<(state: Record<string, unknown>) => Record<string, unknown>>(
      selectionMod,
      ["commitStagedBatch", "ratifyStagedBatch", "applyBatchRatification"],
      "selectionWorkbench.commitStagedBatch",
    );
    assert.equal(requiresFourEyes({ tier: "bilateral", actions: { nature: "INCLUDE" } }), true);
    const committed = commitBatch({
      staged: [
        {
          companyUuid: rwe.companyUuid,
          tier: "bilateral",
          actions: { nature: "INCLUDE" },
          promotedExpectationIds: ["EXP-NAT-01", "EXP-NAT-02"],
        },
      ],
      lifecycleHistory: [],
    });
    assert.ok(((committed.lifecycleHistory ?? committed.history ?? []) as unknown[]).length >= 1);

    // 3. Triage Inbox ratifies Broken Commitment (Step 2 -> 3) & War-Room updates Escalation + R8 Barriers
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      triageMod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "triageInbox.handleTriageShortcut",
    );
    const buildLadder = resolveExport<(step: number) => Record<string, unknown>>(
      warRoomMod,
      ["buildEscalationLadder", "formatEscalationLadder", "getEscalationStepState"],
      "issuerWarRoom.buildEscalationLadder",
    );
    const formatBarrier = resolveExport<(rating: "H" | "M" | "L", region: string, pillar: string) => unknown>(
      warRoomMod,
      ["formatBarrierRating", "formatTransitionBarrier", "describeBarrierRating", "getBarrierPolarityLabel"],
      "issuerWarRoom.formatBarrierRating",
    );

    const ratified = handleKey(
      { key: "a", target: { tagName: "BODY" } },
      { items: [{ id: "t-rwe-broken", status: "pending", category: "Broken Commitment" }], selectedIndex: 0, filter: "pending" },
    );
    assert.match(JSON.stringify(ratified), /ratify|primary|t-rwe-broken/i);
    assertEscalationWarningState(buildLadder(3), "T4-FE-01 step 3");
    assertBarrierPolarityR8("M", stringifyBarrierOutput(formatBarrier("M", "EU", "Regulation")));
    assertBarrierPolarityR8("H", stringifyBarrierOutput(formatBarrier("H", "China", "Technology")));

    // 4. Layer A Zero-Leakage before vs after Four-Eyes L4 approval + non-approver external UI rule
    const maskRow = resolveExport<(row: Record<string, unknown>, audience: "external" | "internal_audit") => Record<string, unknown>>(
      reportMod,
      ["projectLayerARow", "maskLayerARow", "formatLayerARow"],
      "stewardshipReporting.projectLayerARow",
    );
    const exportCsv = resolveExport<(rows: readonly Record<string, unknown>[], audience: "external" | "internal_audit") => string>(
      reportMod,
      ["exportLayerACsv", "buildLayerACsv", "serializeLayerACsv"],
      "stewardshipReporting.exportLayerACsv",
    );
    const canShowInlineApprove = resolveExport<
      (opts: { role: string; audience: "external" | "internal_audit"; validationStatus: string }) => boolean
    >(
      reportMod,
      ["canShowInlineApprove", "shouldShowInlineApprove", "canRenderInlineApprove"],
      "stewardshipReporting.canShowInlineApprove",
    );
    const canRatify = resolveExport<(flags: readonly unknown[], role: string) => boolean>(
      reportMod,
      ["canRatifyLayerB", "canRatifyNarrative", "isLayerBRatifiable"],
      "stewardshipReporting.canRatifyLayerB",
    );

    const pendingL4 = {
      case_id: "case-rwe-q1",
      issuer_name: rwe.issuerName,
      interaction_class: "Engagement",
      voice_eligible: true,
      ambition_level: "Strategic",
      influence_level: 4,
      proposed_influence_level: 4,
      validation_status: "Pending Review",
      influence_rationale: "Proposed L4 for lignite CapEx ring-fence",
      sec_npx_accessions: rwe.npxAccessions.join("; "),
    };
    const extBefore = maskRow(pendingL4, "external");
    assert.equal(extBefore.reportable_influence_level ?? null, null);
    assert.equal("proposed_influence_level" in extBefore, false, "External unapproved row must omit proposed_influence_level");
    assertNoHeldScoreLeakage(JSON.stringify(extBefore), 4);
    assert.equal(canShowInlineApprove({ role: "viewer", audience: "external", validationStatus: "Pending Review" }), false);

    const extCsvBefore = exportCsv([pendingL4], "external");
    assert.equal(parseCsvLine(extCsvBefore.trim().split(/\r?\n/)[0] ?? "").length, CANONICAL_LAYER_A_EXTERNAL_52_COLS.length);
    assertNoHeldScoreLeakage(extCsvBefore, 4);

    const extAfter = maskRow({ ...pendingL4, validation_status: "Approved", validator_name: "approver_b" }, "external");
    assert.equal(extAfter.reportable_influence_level, 4);
    assert.equal(extAfter.derived_voice_category, "Transformation");

    // 5. Layer B E8 compliance gate blocks risky draft, then passes once human rewrites phrase
    assert.equal(canRatify([E8_BLOCKLIST_TEST_PHRASES[0]], "approver"), false);
    assert.equal(canRatify([], "approver"), true);
  });

  test("T4-FE-02: Multi-Mandate Nordic Sovereign & UK DB Overlay (R6 Zero Duplication, Counterfactual Alpha & Packets)", async () => {
    const overlayMod = await requireLibModule("clientOverlay.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const switchMandate = resolveExport<(state: Record<string, unknown>, id: string) => Record<string, unknown>>(
      overlayMod,
      ["switchMandate", "selectMandate", "applyMandateSelection", "createMandateState"],
      "clientOverlay.switchMandate",
    );
    const computePortal = resolveExport<(cases: readonly unknown[], exceptions: readonly unknown[]) => Record<string, unknown>>(
      overlayMod,
      ["computeClientOverlaySummary", "buildClientPortalSummary", "computeHouseTruthReuse"],
      "clientOverlay.computeClientOverlaySummary",
    );
    const computeAlpha = resolveExport<
      (metrics: readonly { metric: string; engagedPct: number; controlPct: number }[]) => Record<string, unknown>[]
    >(
      overlayMod,
      ["computeCounterfactualAttribution", "computeCounterfactualAlpha", "buildCounterfactualSeries"],
      "clientOverlay.computeCounterfactualAttribution",
    );
    const formatMandate = resolveExport<(m: Record<string, unknown>) => string>(
      overlayMod,
      ["formatMandateLabel", "formatMandateSummary", "formatClientAum"],
      "clientOverlay.formatMandateLabel",
    );
    const detectConflicts = resolveExport<(issuer: Record<string, unknown>, draft: Record<string, unknown>) => unknown[]>(
      selectionMod,
      ["detectOverlayConflicts", "checkOverlayConflicts", "evaluateOverlayConflicts"],
      "selectionWorkbench.detectOverlayConflicts",
    );
    const filterLayerA = resolveExport<(rows: readonly Record<string, unknown>[], opts: Record<string, unknown>) => Record<string, unknown>[]>(
      reportMod,
      ["filterLayerARows", "selectLayerARows", "buildLayerALedger"],
      "stewardshipReporting.filterLayerARows",
    );

    const nordic = switchMandate({}, "nordic");
    const ukdb = switchMandate(nordic, "ukdb");
    assert.equal(Boolean(nordic.isClientOverlay ?? nordic.showOverlayDot), true);
    assert.equal(Boolean(ukdb.isClientOverlay ?? ukdb.showOverlayDot), true);

    const labels = [
      formatMandate({ id: "nordic", name: "Nordic Sovereign", aumEur: 4_200_000_000 }),
      formatMandate({ id: "ukdb", name: "UK DB Pension", aumEur: 2_100_000_000 }),
    ];
    assertStrictEurOnly(labels, { requireEurMarker: true, label: "T4-FE-02 Mandate labels" });

    // R6 Zero duplication: House Truth cases stay 4, exceptions stored only as delta
    const houseCases = SPOTLIGHT_ISSUERS.slice(0, 4).map((i) => ({ caseId: i.companyUuid }));
    const nordicExceptions = [{ caseId: SPOTLIGHT_ISSUERS[4].companyUuid, kind: "escalation_higher", clientPosition: "30d SLA" }];
    const portal = computePortal(houseCases, nordicExceptions);
    assert.equal(houseCases.length, 4, "House Truth case array must not be duplicated");
    assertStrictEurOnly(portal, { label: "T4-FE-02 Nordic portal summary" });

    // Nordic conflict guard on Glencore Norm Violations (severity 5/5)
    const conflicts = detectConflicts(SPOTLIGHT_ISSUERS[4], {
      mandateId: "nordic",
      actions: { norm_violations: "TERMINATE" },
    });
    assert.ok(conflicts.length >= 1);

    // Deterministic Counterfactual Outcome Attribution
    const alphaRows = computeAlpha([
      { metric: "Net-Zero CapEx Alignment", engagedPct: 71.0, controlPct: 43.5 },
      { metric: "AGM Climate Resolution Adoption", engagedPct: 64.0, controlPct: 39.0 },
    ]);
    assert.equal(Number(alphaRows[0].alphaPp ?? alphaRows[0].alpha_pp), 27.5);
    assert.equal(Number(alphaRows[1].alphaPp ?? alphaRows[1].alpha_pp), 25.0);

    // UK DB client-scoped Layer A returns strictly its 2 held issuers
    const ukdbRows = filterLayerA(
      [
        { case_id: "c-rwe", voice_eligible: true, mandate_ids: ["nordic", "ukdb"] },
        { case_id: "c-tte", voice_eligible: true, mandate_ids: ["nordic", "ukdb"] },
        { case_id: "c-glen", voice_eligible: true, mandate_ids: ["nordic"] },
        { case_id: "c-enr", voice_eligible: true, mandate_ids: ["nordic"] },
      ],
      { audience: "external", mandateId: "ukdb" },
    );
    assert.equal(ukdbRows.length, 2, "UK DB Layer A export must include strictly its 2 held issuers");
  });

  test("T4-FE-03: GoRules v2.5-rc1 WASM 2.0.2 Parity -> Selection Drift -> Batch Ratification & Zero-Survivorship Termination", async () => {
    const pkgAudit = loadPackageVersions();
    assert.equal(pkgAudit.lockstepMatch, true, "GoRules ZEN 2.0.2 lockstep must hold across frontend & backend");

    const zen = await loadZenWasmInNode();
    const policyMod = await requireLibModule("policySimulator.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");

    const simulate = resolveExport<(issuers: readonly unknown[], params: Record<string, unknown>) => Record<string, unknown>>(
      policyMod,
      ["simulatePolicy", "runPolicySimulation", "evaluatePolicyWhatIf"],
      "policySimulator.simulatePolicy",
    );
    const validateDraft = resolveExport<(draft: Record<string, unknown>) => Record<string, unknown>>(
      selectionMod,
      ["validateSelectionDraft", "canRatifySelectionDraft", "validateDraftForRatify"],
      "selectionWorkbench.validateSelectionDraft",
    );
    const commitBatch = resolveExport<(state: Record<string, unknown>) => Record<string, unknown>>(
      selectionMod,
      ["commitStagedBatch", "ratifyStagedBatch", "applyBatchRatification"],
      "selectionWorkbench.commitStagedBatch",
    );

    const hei = SPOTLIGHT_ISSUERS[2];
    const baseEval = await zen.evaluate(SAMPLE_JDM_COVERAGE_GRAPH, {
      exposure_eur_m: hei.aggregatedEur / 1_000_000,
      composite_risk: hei.compositeRisk,
      walk_talk_gap: hei.walkTalkGap,
      escalation_step: hei.escalationStep,
    });
    const rcEval = await zen.evaluate(SAMPLE_JDM_V25_GRAPH, {
      exposure_eur_m: hei.aggregatedEur / 1_000_000,
      composite_risk: hei.compositeRisk,
      green_capex_pct: hei.greenCapexPct,
      escalation_step: hei.escalationStep,
    });
    assert.equal(baseEval.tier, "letter");
    assert.equal(rcEval.tier, "bilateral");

    const sim = simulate(SPOTLIGHT_ISSUERS, { aum: 50, sla: 45, gap: 15, chairRule: true, capexRule: true });
    assert.ok(Number(sim.tiersFlipped ?? sim.tiers_flipped ?? 0) >= 1);
    assertStrictEurOnly(sim, { label: "T4-FE-03 v2.5-rc1 simulation" });

    // Missing exitReason blocked on Ørsted Nature termination; objectives_met succeeds
    const blockedTerm = validateDraft({ actions: { nature: "TERMINATE" }, exitReason: "" });
    assert.equal(Boolean(blockedTerm.valid ?? blockedTerm.ok ?? blockedTerm.canRatify), false);

    const validTerm = validateDraft({ actions: { nature: "TERMINATE" }, exitReason: "objectives_met" });
    assert.equal(Boolean(validTerm.valid ?? validTerm.ok ?? validTerm.canRatify), true);

    // Batch commit preserves archived lifecycle history (zero survivorship bias)
    const priorHistory = [{ id: "hist-prior-1", companyUuid: "orsted-uuid", action: "INCLUDE", programmeId: "nature" }];
    const batchResult = commitBatch({
      staged: [
        { companyUuid: hei.companyUuid, tier: "bilateral", actions: { climate: "INCLUDE" }, promotedExpectationIds: ["EXP-CLIM-01"] },
        { companyUuid: "orsted-uuid", tier: "letter", actions: { nature: "TERMINATE" }, exitReason: "objectives_met", promotedExpectationIds: [] },
      ],
      lifecycleHistory: priorHistory,
    });
    const history = (batchResult.lifecycleHistory ?? batchResult.history ?? []) as Record<string, unknown>[];
    assert.ok(history.length >= 3, "Zero survivorship bias: prior history + new INCLUDE + TERMINATE events must all persist");
  });

  test("T4-FE-04: Routine Dialogue Exclusion, Passive Signatory Role Cap & Zero-Form Capture Promotion", async () => {
    const warRoomMod = await requireLibModule("issuerWarRoom.ts");
    const selectionMod = await requireLibModule("selectionWorkbench.ts");
    const triageMod = await requireLibModule("triageInbox.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const buildHeader = resolveExport<(issuer: Record<string, unknown>) => Record<string, unknown>>(
      warRoomMod,
      ["buildWarRoomHeader", "formatWarRoomHeader", "getVoiceEligibilityBadge"],
      "issuerWarRoom.buildWarRoomHeader",
    );
    const validateRoleCap = resolveExport<(role: string, level: number) => boolean>(
      warRoomMod,
      ["isInfluenceAllowedForRole", "validateCoalitionRoleCap", "checkRoleCap"],
      "issuerWarRoom.validateCoalitionRoleCap",
    );
    const exportCsv = resolveExport<(rows: readonly Record<string, unknown>[], audience: "external" | "internal_audit") => string>(
      reportMod,
      ["exportLayerACsv", "buildLayerACsv", "serializeLayerACsv"],
      "stewardshipReporting.exportLayerACsv",
    );
    const applyProposal = resolveExport<(issuer: Record<string, unknown>, proposal: Record<string, unknown>) => Record<string, unknown>>(
      selectionMod,
      ["applyGoRulesProposal", "applyPolicyProposal"],
      "selectionWorkbench.applyGoRulesProposal",
    );
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      triageMod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "triageInbox.handleTriageShortcut",
    );

    const veloce = SPOTLIGHT_ISSUERS[5]; // Routine Dialogue
    const glencore = SPOTLIGHT_ISSUERS[4]; // Passive Signatory (max L2)

    // 1. Veloce Dialogue excluded in War-Room & External Layer A (52 cols), visible in Internal Audit (53 cols)
    assert.match(JSON.stringify(buildHeader(veloce)), /excluded|dialogue/i);
    const rows = [
      { case_id: "c-glen", issuer_name: glencore.issuerName, interaction_class: "Engagement", voice_eligible: true, coalition_role: "Passive Signatory", influence_level: 2, validation_status: "Not Required" },
      { case_id: "c-veloce", issuer_name: veloce.issuerName, interaction_class: "Dialogue", voice_eligible: false, coalition_role: "N/A (Individual)", influence_level: null, validation_status: "Unscored" },
    ];
    const extCsv = exportCsv(rows, "external");
    assert.equal(extCsv.includes("Veloce Cloud Systems SA"), false, "Dialogue must never appear in external 52-col CSV");
    const intCsv = exportCsv(rows, "internal_audit");
    assert.equal(parseCsvLine(intCsv.trim().split(/\r?\n/)[0] ?? "").length, CANONICAL_LAYER_A_INTERNAL_53_COLS.length);
    assert.equal(intCsv.includes("Veloce Cloud Systems SA"), true, "Dialogue must appear in internal_audit 53-col CSV");

    // 2. Passive Signatory role cap blocks L3, allows L2
    assert.equal(validateRoleCap(glencore.coalitionRole, 3), false);
    assert.equal(validateRoleCap(glencore.coalitionRole, 2), true);

    // 3. Upgrade Veloce from Dialogue -> Formal Engagement (AI, Letter) and ratify PM Voice Capture via keyboard
    const upgraded = applyProposal(veloce, {
      recommendedTier: "letter",
      recommendedInteractionClass: "Engagement",
      recommendedActions: { ai: "INCLUDE" },
    });
    assert.equal(String(upgraded.interactionClass ?? upgraded.interaction_class), "Engagement");
    assert.match(JSON.stringify(buildHeader({ ...veloce, interactionClass: "Engagement" })), /eligible|engagement/i);

    const keyRatify = handleKey(
      { key: "a", target: { tagName: "BODY" } },
      { items: [{ id: "t-pm-capture-veloce", status: "pending", category: "PM Voice Capture" }], selectedIndex: 0, filter: "pending" },
    );
    assert.match(JSON.stringify(keyRatify), /ratify|primary|t-pm-capture-veloce/i);
  });

  test("T4-FE-05: Peak Proxy Season Focus Mode (4 Verified SEC N-PX Issuers) + Inbox Zero + E8-Cleared Anonymised Layer B", async () => {
    const triageMod = await requireLibModule("triageInbox.ts");
    const reportMod = await requireLibModule("stewardshipReporting.ts");

    const filterTriage = resolveExport<(items: readonly unknown[], opts: Record<string, unknown>) => unknown[]>(
      triageMod,
      ["filterTriageItems", "filterTriageQueue", "selectVisibleTriageItems"],
      "triageInbox.filterTriageItems",
    );
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      triageMod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "triageInbox.handleTriageShortcut",
    );
    const computeTriageKpis = resolveExport<(items: readonly unknown[]) => Record<string, unknown>>(
      triageMod,
      ["computeTriageKpis", "getInboxZeroState", "buildTriageKpis"],
      "triageInbox.computeTriageKpis",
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

    const spotlightNpx = SPOTLIGHT_ISSUERS.slice(0, 4);
    const triageItems = [
      { id: "px-1", status: "pending", proxyRelevant: true, issuerName: spotlightNpx[0].issuerName, npx: "0001021408-24-004974" },
      { id: "px-2", status: "pending", proxyRelevant: true, issuerName: spotlightNpx[1].issuerName, npx: "0001438934-25-002318" },
      { id: "non-px", status: "pending", proxyRelevant: false, issuerName: spotlightNpx[2].issuerName },
    ];

    // 1. Proxy Season Focus Mode narrows strictly to proxy-relevant checkpoints
    const proxyQueue = filterTriage(triageItems, { status: "pending", proxyMode: true, proxyOnly: true });
    assert.equal(proxyQueue.length, 2);

    // 2. Typing rationale inside TEXTAREA suppresses key 'A'; outside TEXTAREA ratifies cleanly to Inbox Zero
    const suppressed = handleKey({ key: "a", target: { tagName: "TEXTAREA" } }, { items: proxyQueue, selectedIndex: 0, filter: "pending" });
    assert.ok(suppressed && typeof suppressed === "object", "Suppressed Key A inside TEXTAREA must return an object");
    assert.equal(suppressed.action ?? suppressed.type ?? suppressed.kind ?? "noop", "noop");
    assert.doesNotMatch(
      JSON.stringify(suppressed),
      /ratify|primary/i,
      "Suppressed Key A inside TEXTAREA must not emit ratify/primary dispatch",
    );
    assert.notEqual(suppressed.handled, true, "Suppressed Key A inside TEXTAREA must not mark event handled");
    if (suppressed.selectedIndex !== undefined || suppressed.nextIndex !== undefined) {
      assert.equal(suppressed.selectedIndex ?? suppressed.nextIndex, 0, "Suppressed Key A inside TEXTAREA must not change selectedIndex");
    }

    const ratified1 = handleKey({ key: "a", target: { tagName: "BODY" } }, { items: proxyQueue, selectedIndex: 0, filter: "pending" });
    assert.match(JSON.stringify(ratified1), /ratify|primary|px-1/i);

    const inboxZero = computeTriageKpis(proxyQueue.map((i) => ({ ...(i as Record<string, unknown>), status: "ratified" })));
    assert.match(JSON.stringify(inboxZero), /green|clear|success/i);

    // 3. E8-cleared portfolio Layer B anonymises all 4 verified SEC N-PX spotlight issuers while keeping accessions & EUR
    assert.equal(canRatify([], "approver"), true);
    let portfolioNarrative = spotlightNpx
      .map(
        (iss) =>
          `${iss.issuerName} (${iss.ticker}, ISIN ${iss.isin}, LEI ${iss.lei}) — EUR ${(iss.aggregatedEur / 1e6).toFixed(0)}M, N-PX: ${iss.npxAccessions.join(", ")}`,
      )
      .join("\n");

    spotlightNpx.forEach((iss, idx) => {
      portfolioNarrative = anonymise(portfolioNarrative, iss, `European Spotlight Issuer ${idx + 1}`);
    });

    for (const iss of spotlightNpx) {
      for (const token of [iss.issuerName, iss.ticker, iss.isin, iss.lei]) {
        assert.equal(
          portfolioNarrative.toLowerCase().includes(token.toLowerCase()),
          false,
          `Anonymised portfolio Layer B leaked identifier "${token}"`,
        );
      }
    }
    assert.ok(portfolioNarrative.includes("0001021408-24-004974"), "Verified SEC N-PX provenance must remain intact");
    assert.ok(portfolioNarrative.includes("0001438934-26-002287"), "Verified SEC N-PX provenance must remain intact");
    assertStrictEurOnly(portfolioNarrative, { requireEurMarker: true, label: "T4-FE-05 Anonymised Layer B" });
  });
});
