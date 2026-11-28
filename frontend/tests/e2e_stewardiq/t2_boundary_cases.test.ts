import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { redirectHash, safeDecode } from "../../src/lib/nav.ts";
import { WORKSPACES } from "../../src/lib/processes.ts";
import {
  CANONICAL_3_BARRIER_PILLARS,
  CANONICAL_3_BARRIER_REGIONS,
  CANONICAL_5_EXIT_REASONS,
  E8_BLOCKLIST_TEST_PHRASES,
  RETIRED_TIER_KEYS,
  SAMPLE_JDM_COVERAGE_GRAPH,
  SPOTLIGHT_ISSUERS,
  assertBarrierPolarityR8,
  assertNoHeldScoreLeakage,
  assertStrictEurOnly,
  parseCsvLine,
  requireLibModule,
  resolveExport,
  stringifyBarrierOutput,
} from "./helpers.ts";

describe("Tier 2 — R5 Strict EUR Currency Audit (Zero $ or £ Across All Workspaces)", () => {
  test("T2-R5-01: Portfolio Monitor KPIs, tooltips & CSV export emit EUR only with zero $ or £", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const formatEur = resolveExport<(n: number) => string>(
      mod,
      ["formatEur", "formatCurrencyEur", "formatEurCompact"],
      "PortfolioMonitor EUR formatter",
    );
    const exportCsv = resolveExport<(rows: readonly unknown[]) => string>(
      mod,
      ["exportRiskLedgerCsv", "exportLedgerCsv", "serializeLedgerCsv"],
      "PortfolioMonitor CSV exporter",
    );

    const formattedSamples = [0, 28_000_000, 105_000_000, 4_200_000_000].map((v) => formatEur(v));
    assertStrictEurOnly(formattedSamples, { requireEurMarker: true, label: "PortfolioMonitor formatted EUR" });

    const csv = exportCsv(SPOTLIGHT_ISSUERS);
    assertStrictEurOnly(csv, { requireEurMarker: true, label: "PortfolioMonitor CSV" });
  });

  test("T2-R5-02: Selection Workbench sliders, dossier & auto-drafted memo emit EUR only", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const buildMemo = resolveExport<(issuer: Record<string, unknown>, draft: Record<string, unknown>) => string>(
      mod,
      ["buildDecisionMemo", "generateDecisionMemo", "draftSelectionMemo"],
      "SelectionWorkbench decision memo generator",
    );

    const memo = buildMemo(SPOTLIGHT_ISSUERS[0], {
      tier: "bilateral",
      actions: { nature: "INCLUDE" },
    });
    assertStrictEurOnly(memo, { requireEurMarker: true, label: "SelectionWorkbench memo" });
  });

  test("T2-R5-03: Policy Simulator AUM controls & delta rows emit EUR only", async () => {
    const mod = await requireLibModule("policySimulator.ts");
    const simulate = resolveExport<(issuers: readonly unknown[], params: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["simulatePolicy", "runPolicySimulation", "evaluatePolicyWhatIf"],
      "PolicySimulator",
    );
    const result = simulate(SPOTLIGHT_ISSUERS, { aum: 50, sla: 45, gap: 20, chairRule: true, capexRule: true });
    assertStrictEurOnly(result, { label: "PolicySimulator output" });
  });

  test("T2-R5-04: Client Overlay & Mandate Switcher format AUM/exposure strictly in EUR", async () => {
    const mod = await requireLibModule("clientOverlay.ts");
    const formatMandate = resolveExport<(mandate: Record<string, unknown>) => string>(
      mod,
      ["formatMandateLabel", "formatMandateSummary", "formatClientAum"],
      "ClientOverlay mandate formatter",
    );

    const nordicLabel = formatMandate({ id: "nordic", name: "Nordic Sovereign", aumEur: 4_200_000_000 });
    const ukdbLabel = formatMandate({ id: "ukdb", name: "UK DB Pension", aumEur: 2_100_000_000 });
    assertStrictEurOnly([nordicLabel, ukdbLabel], { requireEurMarker: true, label: "ClientOverlay mandate labels" });
  });

  test("T2-R5-05: Stewardship Reporting Layer A & Layer B outputs contain zero $ or £ drift", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const buildBrief = resolveExport<(opts: Record<string, unknown>) => string>(
      mod,
      ["renderLayerBMarkdown", "buildLayerBMarkdown", "generateLayerBNarrative"],
      "StewardshipReporting Layer B renderer",
    );

    const md = buildBrief({
      framework: "client_brief",
      issuer: SPOTLIGHT_ISSUERS[0],
      exposureEur: 165_000_000,
    });
    assertStrictEurOnly(md, { label: "StewardshipReporting Layer B markdown" });
  });
});

describe("Tier 2 — R7 Zero-Leakage UI/CSV Masking & Non-Approver External UI Rule", () => {
  test("T2-F30-01: held L3+ Pending Review masks score, formula & influence_rationale with zero raw L4 leakage", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const maskRow = resolveExport<(row: Record<string, unknown>, audience: "external" | "internal_audit") => Record<string, unknown>>(
      mod,
      ["projectLayerARow", "maskLayerARow", "formatLayerARow"],
      "StewardshipReporting Layer A zero-leakage masker",
    );
    const exportCsv = resolveExport<(rows: readonly Record<string, unknown>[], audience: "external" | "internal_audit") => string>(
      mod,
      ["exportLayerACsv", "buildLayerACsv", "serializeLayerACsv"],
      "StewardshipReporting Layer A CSV",
    );

    const heldPending = {
      case_id: "case-rwe-1",
      issuer_name: "RWE AG",
      interaction_class: "Engagement",
      voice_eligible: true,
      ambition_level: "Strategic",
      influence_level: 4,
      proposed_influence_level: 4,
      validation_status: "Pending Review",
      influence_rationale: "Analyst proposes L4 breakthrough on Brevik CCS and lignite exit",
    };

    const masked = maskRow(heldPending, "external");
    assert.equal(masked.reportable_influence_level ?? null, null, "Held L4 reportable_influence_level must be NULL");
    assert.equal("proposed_influence_level" in masked, false, "External masked row must omit proposed_influence_level");
    assert.equal(masked.reporting_gate_status, "HELD - PENDING VALIDATION");
    assert.equal(masked.derived_voice_category, "Pending Assessment");
    assert.equal(masked.influence_rationale, "Held pending four-eyes validation");
    assert.equal(
      masked.voice_derivation_formula,
      "voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)",
    );
    assertNoHeldScoreLeakage(JSON.stringify(masked), 4);

    // Also verify canonical L3+ formula does not false-positive on held L3 while still forbidding raw L3/numeric leaks
    const heldPendingL3 = {
      ...heldPending,
      case_id: "case-rwe-2",
      influence_level: 3,
      proposed_influence_level: 3,
      influence_rationale: "Analyst proposes L3 interim milestone",
    };
    const maskedL3 = maskRow(heldPendingL3, "external");
    assert.equal(maskedL3.reportable_influence_level ?? null, null, "Held L3 reportable_influence_level must be NULL");
    assert.equal("proposed_influence_level" in maskedL3, false, "External masked L3 row must omit proposed_influence_level");
    assert.equal(
      maskedL3.voice_derivation_formula,
      "voice_eligible=TRUE & L3+ held pending 4-Eyes -> NULL (MASKED)",
    );
    assertNoHeldScoreLeakage(JSON.stringify(maskedL3), 3);

    const csv = exportCsv([heldPending], "external");
    const csvLines = csv.trim().split(/\r?\n/);
    const csvHeaders = parseCsvLine(csvLines[0] ?? "");
    assert.equal(
      csvHeaders.includes("proposed_influence_level"),
      false,
      "External CSV must not contain proposed_influence_level column",
    );
    const reportableIdx = csvHeaders.indexOf("reportable_influence_level");
    if (reportableIdx >= 0 && csvLines[1]) {
      const dataRow = parseCsvLine(csvLines[1]);
      assert.notEqual(dataRow[reportableIdx]?.trim(), "4", "External CSV reportable_influence_level must not leak held L4");
    }
    assertNoHeldScoreLeakage(csv, 4);
  });

  test("T2-F30-02: held L3+ Revision Requested masks score, rationale & formula with REVISION REQUESTED status", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const maskRow = resolveExport<(row: Record<string, unknown>, audience: "external" | "internal_audit") => Record<string, unknown>>(
      mod,
      ["projectLayerARow", "maskLayerARow", "formatLayerARow"],
      "StewardshipReporting Layer A zero-leakage masker",
    );

    const revisionRow = {
      case_id: "case-tte-1",
      issuer_name: "TotalEnergies SE",
      interaction_class: "Engagement",
      voice_eligible: true,
      ambition_level: "Operational",
      influence_level: 5,
      proposed_influence_level: 5,
      validation_status: "Revision Requested",
      influence_rationale: "Proposed Level 5 pending confounders rewrite",
    };

    const masked = maskRow(revisionRow, "external");
    assert.equal(masked.reportable_influence_level ?? null, null);
    assert.equal("proposed_influence_level" in masked, false, "External revision-requested row must omit proposed_influence_level");
    assert.equal(masked.reporting_gate_status, "REVISION REQUESTED");
    assert.equal(masked.derived_voice_category, "Pending Assessment");
    assert.equal(masked.influence_rationale, "Held pending four-eyes validation");
    assertNoHeldScoreLeakage(JSON.stringify(masked), 5);
  });

  test("T2-F30-03: Routine Dialogues are excluded from External Layer A even when includeDialogues=true", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const filterRows = resolveExport<
      (rows: readonly Record<string, unknown>[], opts: Record<string, unknown>) => Record<string, unknown>[]
    >(
      mod,
      ["filterLayerARows", "selectLayerARows", "buildLayerALedger"],
      "StewardshipReporting Layer A row filter",
    );

    const rows = [
      { case_id: "c-eng", issuer_name: "RWE AG", interaction_class: "Engagement", voice_eligible: true },
      { case_id: "c-dlg", issuer_name: "Veloce Cloud Systems SA", interaction_class: "Dialogue", voice_eligible: false },
    ];

    const extRows = filterRows(rows, { audience: "external", includeDialogues: true });
    assert.equal(extRows.length, 1, "External audience MUST exclude Routine Dialogues even when includeDialogues=true");
    assert.equal(extRows[0].case_id, "c-eng");

    const intRows = filterRows(rows, { audience: "internal_audit", includeDialogues: true });
    assert.equal(intRows.length, 2, "Internal Audit audience may include Routine Dialogues");
  });

  test("T2-F30-04: approved L4/L5 on Transparency ambition derives Contributory (NOT Transformation)", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const deriveCategory = resolveExport<(row: Record<string, unknown>) => string>(
      mod,
      ["deriveVoiceCategory", "computeDerivedVoiceCategory"],
      "StewardshipReporting derived_voice_category",
    );

    assert.equal(
      deriveCategory({ voice_eligible: true, influence_level: 4, validation_status: "Approved", ambition_level: "Transparency" }),
      "Contributory",
      "Validated L4 with Transparency ambition must derive Contributory, not Transformation",
    );
    assert.equal(
      deriveCategory({ voice_eligible: true, influence_level: 5, validation_status: "Approved", ambition_level: "Transparency" }),
      "Contributory",
      "Validated L5 with Transparency ambition must derive Contributory, not Transformation",
    );
  });

  test("T2-F30-05: non-approver external UI rule hides inline Approve button for viewer, analyst & external audience", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const canShowInlineApprove = resolveExport<
      (opts: { role: string; audience: "external" | "internal_audit"; validationStatus: string }) => boolean
    >(
      mod,
      ["canShowInlineApprove", "shouldShowInlineApprove", "canRenderInlineApprove"],
      "StewardshipReporting non-approver external UI guard",
    );

    assert.equal(
      canShowInlineApprove({ role: "viewer", audience: "external", validationStatus: "Pending Review" }),
      false,
      "viewer must never see inline Approve button",
    );
    assert.equal(
      canShowInlineApprove({ role: "analyst", audience: "internal_audit", validationStatus: "Pending Review" }),
      false,
      "analyst must never see inline Approve button",
    );
    assert.equal(
      canShowInlineApprove({ role: "approver", audience: "external", validationStatus: "Pending Review" }),
      false,
      "external audience mode must never render inline Approve buttons",
    );
    assert.equal(
      canShowInlineApprove({ role: "approver", audience: "internal_audit", validationStatus: "Pending Review" }),
      true,
      "approver in internal_audit mode on Pending Review may see inline Approve action",
    );
  });
});

describe("Tier 2 — R8 Transition Barrier Polarity Guard & Coalition Role Caps", () => {
  test("T2-F24-01: R8 polarity guard across all 3 ratings x 3 pillars x 3 regions forbids inversion", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const formatBarrier = resolveExport<(rating: "H" | "M" | "L", region: string, pillar: string) => unknown>(
      mod,
      ["formatBarrierRating", "formatTransitionBarrier", "describeBarrierRating", "getBarrierPolarityLabel"],
      "IssuerWarRoom R8 barrier formatter",
    );

    for (const region of CANONICAL_3_BARRIER_REGIONS) {
      for (const pillar of CANONICAL_3_BARRIER_PILLARS) {
        const hText = stringifyBarrierOutput(formatBarrier("H", region, pillar));
        const mText = stringifyBarrierOutput(formatBarrier("M", region, pillar));
        const lText = stringifyBarrierOutput(formatBarrier("L", region, pillar));
        assertBarrierPolarityR8("H", hText);
        assertBarrierPolarityR8("M", mText);
        assertBarrierPolarityR8("L", lText);
      }
    }
  });

  test("T2-F24-02: stale barrier (>548 days) preserves confidence independently from staleness flag", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const evaluateStaleness = resolveExport<(cell: Record<string, unknown>, nowIso?: string) => Record<string, unknown>>(
      mod,
      ["evaluateBarrierStaleness", "formatBarrierCell", "assessBarrierFreshness"],
      "IssuerWarRoom barrier staleness evaluator",
    );

    const staleCell = evaluateStaleness(
      { rating: "L", confidence: "high", verifiedAt: "2024-01-01T00:00:00Z" },
      "2026-04-15T00:00:00Z",
    );
    assert.equal(Boolean(staleCell.isStale ?? staleCell.is_stale), true, "Cell older than 548 days must be flagged stale");
    assert.equal(
      String(staleCell.confidence ?? "").toLowerCase(),
      "high",
      "Staleness must never downgrade high confidence",
    );
  });

  test("T2-F24-03: War-Room VOICE role-cap guard rejects L3 on Passive Signatory and L5 on Active Participant", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const validateRoleCap = resolveExport<(role: string, level: number) => boolean>(
      mod,
      ["isInfluenceAllowedForRole", "validateCoalitionRoleCap", "checkRoleCap"],
      "IssuerWarRoom coalition role-cap guard",
    );

    assert.equal(validateRoleCap("Passive Signatory", 2), true);
    assert.equal(validateRoleCap("Passive Signatory", 3), false, "Passive Signatory must block L3");
    assert.equal(validateRoleCap("Active Participant", 4), true);
    assert.equal(validateRoleCap("Active Participant", 5), false, "Active Participant must block L5");
    assert.equal(validateRoleCap("Lead Engager", 5), true);
  });
});

describe("Tier 2 — E8 Style Check Gate & Case-Insensitive Anonymisation", () => {
  test("T2-F31-01: canRatifyLayerB hard-blocks whenever >=1 E8 flag exists across all 5 categories", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const canRatify = resolveExport<(flags: readonly unknown[], role: string) => boolean>(
      mod,
      ["canRatifyLayerB", "canRatifyNarrative", "isLayerBRatifiable"],
      "StewardshipReporting E8 canRatifyLayerB",
    );

    for (const item of E8_BLOCKLIST_TEST_PHRASES) {
      assert.equal(
        canRatify([{ category: item.category, phrase: item.phrase }], "approver"),
        false,
        `E8 category "${item.category}" must hard-block Layer B ratification`,
      );
    }

    assert.equal(canRatify([], "viewer"), false, "viewer cannot ratify Layer B even with 0 flags");
    assert.equal(canRatify([], "analyst"), false, "analyst cannot ratify Layer B without approver role");
  });

  test("T2-F31-02: case-insensitive anonymiseBrief strips legal name, ticker, LEI & ISIN completely", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const anonymise = resolveExport<
      (text: string, issuer: { issuerName: string; ticker: string; lei: string; isin: string }, alias?: string) => string
    >(
      mod,
      ["anonymiseBrief", "anonymiseNarrative", "redactIssuerIdentity"],
      "StewardshipReporting anonymiseBrief",
    );

    const rwe = SPOTLIGHT_ISSUERS[0];
    const raw = [
      `# FIR VOICE Brief: ${rwe.issuerName} (${rwe.ticker})`,
      `Case covers rwe ag (LEI ${rwe.lei}, ISIN ${rwe.isin}) and Rwe Ag FY25 disclosures.`,
    ].join("\n");

    const redacted = anonymise(raw, rwe, "European Utility Issuer A");
    for (const forbidden of [rwe.issuerName, "rwe ag", "Rwe Ag", rwe.ticker, rwe.lei, rwe.isin]) {
      assert.equal(
        redacted.toLowerCase().includes(forbidden.toLowerCase()),
        false,
        `Anonymised brief leaked forbidden identifier "${forbidden}"`,
      );
    }
  });

  test("T2-F31-03: Layer B external Markdown keeps unapproved L4 masked as MASKED (HELD)", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const renderMd = resolveExport<(opts: Record<string, unknown>) => string>(
      mod,
      ["renderLayerBMarkdown", "buildLayerBMarkdown", "generateLayerBNarrative"],
      "StewardshipReporting Layer B renderer",
    );

    const md = renderMd({
      framework: "fir_voice",
      audience: "external",
      issuer: SPOTLIGHT_ISSUERS[0],
      includeEvidenceTriad: true,
      voiceRow: {
        influence_level: 4,
        proposed_influence_level: 4,
        validation_status: "Pending Review",
        reportable_influence_level: null,
        influence_rationale: "Analyst proposes L4 on coal exit",
      },
    });
    assertNoHeldScoreLeakage(md, 4);
    assert.match(md, /masked|held|pending/i, "Held L4 in Layer B must display masked/held status");
  });
});

describe("Tier 2 — Selection Workbench Boundary & Edge Cases", () => {
  test("T2-F23-01: 0-action ratify guard blocks draft with all Monitor actions", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const validateDraft = resolveExport<(draft: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["validateSelectionDraft", "canRatifySelectionDraft", "validateDraftForRatify"],
      "SelectionWorkbench 0-action ratify guard",
    );

    const activeRes = validateDraft({
      tier: "letter",
      actions: { climate: "CONTINUE" },
    });
    const activeCanRatify = activeRes.valid ?? activeRes.ok ?? activeRes.canRatify;
    assert.equal(
      typeof activeCanRatify,
      "boolean",
      "Selection validator must return explicit boolean valid/ok/canRatify for active draft",
    );
    assert.equal(activeCanRatify, true, "Draft with an active engagement action must pass validation");

    const res = validateDraft({
      tier: "monitor",
      actions: { climate: "DECLINE_MONITOR", nature: "DECLINE_MONITOR" },
    });
    const canRatify = res.valid ?? res.ok ?? res.canRatify;
    assert.equal(typeof canRatify, "boolean", "Selection validator must return explicit boolean valid/ok/canRatify");
    assert.equal(canRatify, false, "Draft with 0 active actions must be blocked");
  });

  test("T2-F23-02: Bilateral slot overflow (11/10) flags isOverCapacity=true with exact +1 delta", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const computeCapacity = resolveExport<
      (issuers: readonly unknown[], drafts: Record<string, unknown>, maxSlots: number) => Record<string, unknown>
    >(
      mod,
      ["computeCapacityProjection", "projectCapacityAndEmissions", "computeLiveCapacity", "calculateCapacityDelta"],
      "SelectionWorkbench capacity overflow",
    );

    const tenBilateral = Array.from({ length: 10 }, (_, idx) => ({
      ...SPOTLIGHT_ISSUERS[0],
      companyUuid: `00000000-0000-4000-8000-0000000000${String(idx).padStart(2, "0")}`,
      tier: "bilateral",
    }));
    const candidate = { ...SPOTLIGHT_ISSUERS[2], tier: "letter" };

    const proj = computeCapacity(
      [...tenBilateral, candidate],
      { [candidate.companyUuid]: { tier: "bilateral", actions: { climate: "INCLUDE" } } },
      10,
    );
    assert.equal(Number(proj.projBilateral ?? proj.projectedBilateral), 11);
    assert.equal(Boolean(proj.isOverCapacity ?? proj.overCapacity), true, "11/10 Bilateral slots must trigger overflow flag");
  });

  test("T2-F23-03: memoDirty preserves manual edits across field toggles until explicit regenerate", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const updateDraft = resolveExport<
      (draft: Record<string, unknown>, patch: Record<string, unknown>) => Record<string, unknown>
    >(
      mod,
      ["updateSelectionDraft", "applyDraftChange"],
      "SelectionWorkbench memoDirty updater",
    );
    const regenerate = resolveExport<(draft: Record<string, unknown>, issuer: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["regenerateDecisionMemo", "regenerateMemo"],
      "SelectionWorkbench memo regenerate",
    );

    const manualMemo = "Custom analyst memo citing AGM meeting notes.";
    const edited = updateDraft(
      { tier: "bilateral", memo: manualMemo, memoDirty: true, actions: { climate: "CONTINUE" } },
      { coalitionRole: "Lead Engager" },
    );
    assert.equal(edited.memo ?? edited.rationaleMemo, manualMemo, "Manual memo must be preserved while memoDirty=true");
    assert.equal(edited.memoDirty, true);

    const regen = regenerate(edited, SPOTLIGHT_ISSUERS[0]);
    assert.equal(regen.memoDirty, false, "Regenerating memo must clear memoDirty");
    assert.notEqual(regen.memo ?? regen.rationaleMemo, manualMemo, "Regenerate must recompute deterministic memo");
  });

  test("T2-F23-04: overlay conflict guard fires for norm_severity >= 4 and returns [] for severity < 4 on non-hotspot", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const detectConflicts = resolveExport<
      (issuer: Record<string, unknown>, draft: Record<string, unknown>) => unknown[]
    >(
      mod,
      ["detectOverlayConflicts", "checkOverlayConflicts", "evaluateOverlayConflicts"],
      "SelectionWorkbench detectOverlayConflicts",
    );

    const sev4Conflicts = detectConflicts(
      { ...SPOTLIGHT_ISSUERS[4], normSeverity: 4, compositeRisk: 60, aggregatedEur: 50_000_000 },
      { actions: { norm_violations: "TERMINATE" } },
    );
    assert.ok(sev4Conflicts.length >= 1, "Declining/terminating norm_violations with severity >= 4 must flag conflict");

    const sev3Conflicts = detectConflicts(
      { ...SPOTLIGHT_ISSUERS[3], normSeverity: 3, compositeRisk: 54, aggregatedEur: 50_000_000 },
      { actions: { norm_violations: "DECLINE_MONITOR" } },
    );
    assert.equal(sev3Conflicts.length, 0, "severity < 4 on non-hotspot must produce zero overlay conflicts");
  });

  test("T2-F23-05: TERMINATE requires valid canonical exitReason and empty staged batch is rejected/no-op", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const validateDraft = resolveExport<(draft: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["validateSelectionDraft", "canRatifySelectionDraft", "validateDraftForRatify"],
      "SelectionWorkbench exitReason validator",
    );
    const canCommitBatch = resolveExport<(staged: readonly unknown[]) => boolean>(
      mod,
      ["canCommitStagedBatch", "canRatifyBatch"],
      "SelectionWorkbench empty batch guard",
    );

    const missingExit = validateDraft({ actions: { climate: "TERMINATE" }, exitReason: "" });
    assert.equal(Boolean(missingExit.valid ?? missingExit.ok ?? missingExit.canRatify), false);

    const invalidExit = validateDraft({ actions: { climate: "TERMINATE" }, exitReason: "other_reason" });
    assert.equal(Boolean(invalidExit.valid ?? invalidExit.ok ?? invalidExit.canRatify), false);

    for (const reason of CANONICAL_5_EXIT_REASONS) {
      const valid = validateDraft({ actions: { climate: "TERMINATE" }, exitReason: reason });
      assert.equal(Boolean(valid.valid ?? valid.ok ?? valid.canRatify), true, `Valid exitReason "${reason}" must pass`);
    }

    assert.equal(canCommitBatch([]), false, "Batch ratify must be disabled when staged queue is empty");
  });
});

describe("Tier 2 — Triage Inbox Keyboard Shortcut Edge Cases", () => {
  test("T2-F26-01: J, K, A shortcuts are suppressed inside INPUT, TEXTAREA and SELECT elements", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "TriageInbox keyboard shortcut guard",
    );

    const state = { items: [{ id: "t-1", status: "pending" }, { id: "t-2", status: "pending" }], selectedIndex: 0, filter: "pending" };
    for (const tagName of ["INPUT", "TEXTAREA", "SELECT"]) {
      for (const key of ["j", "k", "a", "J", "K", "A"]) {
        const res = handleKey({ key, target: { tagName } }, state);
        assert.ok(res && typeof res === "object", `Shortcut "${key}" inside <${tagName}> must return an object`);
        assert.equal(
          res.action ?? res.type ?? res.kind ?? "noop",
          "noop",
          `Shortcut "${key}" inside <${tagName}> must be suppressed`,
        );
        assert.doesNotMatch(
          JSON.stringify(res),
          /ratify|primary/i,
          `Shortcut "${key}" inside <${tagName}> must not emit ratify/primary dispatch`,
        );
        assert.notEqual(res.handled, true, `Shortcut "${key}" inside <${tagName}> must not mark event handled`);
        if (res.selectedIndex !== undefined || res.nextIndex !== undefined) {
          assert.equal(
            res.selectedIndex ?? res.nextIndex,
            state.selectedIndex,
            `Shortcut "${key}" inside <${tagName}> must not change selectedIndex`,
          );
        }
      }
    }
  });

  test("T2-F26-02: pressing A on ratified tab is a strict no-op (never re-ratifies archived items)", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "TriageInbox ratified tab guard",
    );

    const res = handleKey(
      { key: "a", target: { tagName: "BODY" } },
      { items: [{ id: "t-done", status: "ratified" }], selectedIndex: 0, filter: "ratified" },
    );
    assert.ok(res && typeof res === "object", "Key A on ratified tab must return an object");
    assert.equal(res.action ?? res.type ?? res.kind ?? "noop", "noop", "Key A on ratified tab must not dispatch ratification");
    assert.doesNotMatch(
      JSON.stringify(res),
      /ratify|primary/i,
      "Key A on ratified tab must not emit ratify/primary dispatch",
    );
    assert.notEqual(res.handled, true, "Key A on ratified tab must not mark shortcut handled");
    if (res.selectedIndex !== undefined || res.nextIndex !== undefined) {
      assert.equal(res.selectedIndex ?? res.nextIndex, 0, "Key A on ratified tab must keep selectedIndex unchanged");
    }
  });

  test("T2-F26-03: empty triage queue handles J/K/A/Esc safely without NaN or out-of-bounds index", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "TriageInbox empty queue handler",
    );

    for (const key of ["j", "k", "a", "Escape"]) {
      const res = handleKey({ key, target: { tagName: "BODY" } }, { items: [], selectedIndex: 0, filter: "pending" });
      assert.ok(res && typeof res === "object", `Key "${key}" on empty queue must return a result object`);
      for (const [field, val] of Object.entries(res)) {
        if (typeof val === "number") {
          assert.equal(
            Number.isFinite(val),
            true,
            `Key "${key}" on empty queue produced non-finite numeric field "${field}": ${val}`,
          );
        }
      }
      if (res.selectedIndex !== undefined || res.nextIndex !== undefined) {
        const idx = Number(res.selectedIndex ?? res.nextIndex);
        assert.equal(idx, 0, `Key "${key}" on empty queue must keep index at 0 (got ${idx})`);
      }
      if (key === "a") {
        assert.equal(res.action ?? res.type ?? res.kind ?? "noop", "noop", "Key A on empty queue must be a no-op");
        assert.doesNotMatch(
          JSON.stringify(res),
          /ratify|primary/i,
          "Key A on empty queue must not emit ratify/primary dispatch",
        );
      }
    }
  });
});

describe("Tier 2 — Portfolio Monitor Boundary & Math Edge Cases", () => {
  test("T2-F21-01: empty issuer list produces zeroed KPIs with zero NaN or Infinity", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const computeKpis = resolveExport<(issuers: readonly unknown[]) => Record<string, unknown>>(
      mod,
      ["computePortfolioKpis", "computeKpis", "aggregateKpis", "calculateMonitorKpis"],
      "PortfolioMonitor empty list KPIs",
    );

    const kpis = computeKpis([]);
    for (const [k, v] of Object.entries(kpis)) {
      if (typeof v === "number") {
        assert.equal(Number.isFinite(v), true, `KPI "${k}" must be finite on empty issuer list (got ${v})`);
      }
    }
  });

  test("T2-F21-02: exact Hot-Spot / Watch / Aligned boundary thresholds (105M/28M, composite 72/71.9, gap 15/14)", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const classify = resolveExport<
      (issuer: { compositeRisk: number; aggregatedEur: number; walkTalkGap: number }, opts?: { singleFund?: boolean }) => string
    >(
      mod,
      ["classifyIssuerStatus", "classifyHotspotStatus", "classifyBubbleStatus"],
      "PortfolioMonitor Hot-Spot classifier",
    );

    assert.equal(classify({ compositeRisk: 72, aggregatedEur: 105_000_000, walkTalkGap: 10 }), "HOT-SPOT");
    assert.equal(classify({ compositeRisk: 71.9, aggregatedEur: 105_000_000, walkTalkGap: 10 }), "WATCH");
    assert.equal(classify({ compositeRisk: 72, aggregatedEur: 104_900_000, walkTalkGap: 10 }), "WATCH");

    assert.equal(classify({ compositeRisk: 72, aggregatedEur: 28_000_000, walkTalkGap: 10 }, { singleFund: true }), "HOT-SPOT");
    assert.equal(classify({ compositeRisk: 72, aggregatedEur: 27_900_000, walkTalkGap: 10 }, { singleFund: true }), "WATCH");

    assert.equal(classify({ compositeRisk: 49, aggregatedEur: 20_000_000, walkTalkGap: 15 }), "WATCH");
    assert.equal(classify({ compositeRisk: 49, aggregatedEur: 20_000_000, walkTalkGap: 14 }), "ALIGNED");
  });

  test("T2-F21-03: regex-safe Risk Ledger search & RFC-4180 CSV escaping for commas and quotes", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const searchLedger = resolveExport<(issuers: readonly unknown[], query: string) => unknown[]>(
      mod,
      ["searchRiskLedger", "filterLedgerBySearch", "filterMonitorIssuers"],
      "PortfolioMonitor regex-safe search",
    );
    const exportCsv = resolveExport<(rows: readonly unknown[]) => string>(
      mod,
      ["exportRiskLedgerCsv", "exportLedgerCsv", "serializeLedgerCsv"],
      "PortfolioMonitor RFC-4180 CSV",
    );

    for (const meta of ["(", "[a-z", "*+", "RWE (DE)", "\\"]) {
      assert.doesNotThrow(() => searchLedger(SPOTLIGHT_ISSUERS, meta), `Search query "${meta}" must not throw regex error`);
    }

    const trickyIssuer = { ...SPOTLIGHT_ISSUERS[0], issuerName: "Alpha, \"Beta\" AG" };
    const csv = exportCsv([trickyIssuer]);
    const lines = csv.trim().split(/\r?\n/);
    assert.ok(lines.length >= 2, "CSV export must have header + data row");
    const parsedRow = parseCsvLine(lines[1]);
    assert.ok(
      parsedRow.includes("Alpha, \"Beta\" AG"),
      `RFC-4180 CSV export must preserve comma & double-quote in issuer name (got ${lines[1]})`,
    );
  });

  test("T2-F21-04: Pinned Visuals Canvas safely handles unpinning unknown ID and clearing state", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const pinChart = resolveExport<(canvas: readonly unknown[], item: Record<string, unknown>) => unknown[]>(
      mod,
      ["pinVisual", "pinChartToCanvas", "addPinnedVisual"],
      "PortfolioMonitor pinVisual",
    );
    const unpinChart = resolveExport<(canvas: readonly unknown[], id: string) => unknown[]>(
      mod,
      ["unpinVisual", "removePinnedVisual"],
      "PortfolioMonitor unpinVisual",
    );
    const clearCanvas = resolveExport<() => unknown[]>(
      mod,
      ["clearPinnedVisuals", "clearVisualCanvas"],
      "PortfolioMonitor clearPinnedVisuals",
    );

    const pinned = pinChart([], { id: "v-1", title: "Top Financed Emissions" });
    assert.equal(pinned.length, 1);
    const afterUnknown = unpinChart(pinned, "nonexistent-id");
    assert.equal(afterUnknown.length, 1, "Unpinning unknown ID must be a safe no-op");
    assert.equal(clearCanvas().length, 0);
  });
});

describe("Tier 2 — Policy Simulator Slider Extremes & Retired Tier Guard", () => {
  test("T2-F27-01: slider extremes preserve bilateral+letter+monitor === universe with zero NaN/Infinity", async () => {
    const mod = await requireLibModule("policySimulator.ts");
    const simulate = resolveExport<(issuers: readonly unknown[], params: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["simulatePolicy", "runPolicySimulation", "evaluatePolicyWhatIf"],
      "PolicySimulator extreme bounds",
    );

    const extremes = [
      { aum: 25, sla: 30, gap: 10, chairRule: true, capexRule: true },
      { aum: 150, sla: 90, gap: 45, chairRule: false, capexRule: false },
    ];
    for (const params of extremes) {
      const out = simulate(SPOTLIGHT_ISSUERS, params);
      const dist = (out.simDistribution ?? out.simulatedDistribution ?? out.distribution ?? out) as Record<string, unknown>;
      const b = Number(dist.bilateral ?? 0);
      const l = Number(dist.letter ?? 0);
      const m = Number(dist.monitor ?? 0);
      assert.ok(b >= 0 && l >= 0 && m >= 0, "Tier counts must never be negative");
      assert.equal(
        b + l + m,
        SPOTLIGHT_ISSUERS.length,
        `Tier conservation failed under params=${JSON.stringify(params)}: ${b}+${l}+${m} != ${SPOTLIGHT_ISSUERS.length}`,
      );
      for (const v of Object.values(out)) {
        if (typeof v === "number") {
          assert.equal(Number.isFinite(v), true, "Simulation KPI must never be NaN or Infinity");
        }
      }
    }
  });

  test("T2-F27-02: Policy Simulator validator rejects all retired tier keys", async () => {
    const mod = await requireLibModule("policySimulator.ts");
    const validateGraph = resolveExport<(graph: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["validatePolicyGraph", "validateJdmPolicy", "checkPolicyTierKeys"],
      "PolicySimulator retired tier validator",
    );

    const validRes = validateGraph(SAMPLE_JDM_COVERAGE_GRAPH);
    const validFlag = validRes.valid ?? validRes.ok;
    assert.equal(
      typeof validFlag,
      "boolean",
      "Policy Simulator validator must return explicit boolean valid/ok for canonical SAMPLE_JDM_COVERAGE_GRAPH",
    );
    assert.equal(
      validFlag,
      true,
      "Canonical SAMPLE_JDM_COVERAGE_GRAPH must pass Policy Simulator validator",
    );

    for (const retiredKey of RETIRED_TIER_KEYS) {
      const badGraph = {
        nodes: [{ id: "dt", type: "decisionTableNode", content: { rules: [{ out_tier: `"${retiredKey}"` }] } }],
        edges: [],
      };
      const res = validateGraph(badGraph);
      const isValid = res.valid ?? res.ok;
      assert.equal(
        typeof isValid,
        "boolean",
        `Policy Simulator validator must return explicit boolean valid/ok for retired tier key "${retiredKey}"`,
      );
      assert.equal(
        isValid,
        false,
        `Retired tier key "${retiredKey}" must be rejected by Policy Simulator validator`,
      );
    }
  });
});

describe("Tier 2 — Navigation Redirect Edge Cases & Consolidated Primary Nav Guard", () => {
  test("T2-F28-01: legacy redirect preserves query parameters across redirect", () => {
    const target = redirectHash("#/engagement?company=rwe&programme=climate");
    assert.ok(target !== null, "Expected legacy #/engagement?company=rwe to redirect");
    assert.ok(
      target.includes("company=rwe"),
      `Expected query parameters to be preserved across redirect (got "${target}")`,
    );
  });

  test("T2-F28-02: unknown, empty, root & malformed percent-encoded hashes fail safely without throwing", () => {
    for (const edgeHash of ["", "#", "#/", "#/nonexistent-tab", "#/ENGAGEMENT/", "#/engagement/%E0%A4%A"]) {
      assert.doesNotThrow(() => redirectHash(edgeHash), `redirectHash("${edgeHash}") must not throw`);
    }
    assert.equal(safeDecode("%E0%A4%A"), "%E0%A4%A", "safeDecode must return malformed percent sequences safely");
  });

  test("T2-F28-03: zero redirect cycles across all legacy routes", () => {
    const legacyRoutes = [
      "#/dashboard",
      "#/tape",
      "#/extraction",
      "#/stewardship",
      "#/stewardship/monitoring",
      "#/stewardship/selection",
      "#/steward-workflow",
      "#/engagement",
      "#/engagements",
      "#/portfolio-monitoring/alerts",
      "#/portfolio-monitoring/companies",
      "#/portfolio-monitoring/ask",
    ];
    for (const route of legacyRoutes) {
      const first = redirectHash(route);
      if (first !== null) {
        const second = redirectHash(first);
        assert.equal(
          second,
          null,
          `Redirect cycle or chain detected: "${route}" -> "${first}" -> "${second}"`,
        );
      }
    }
  });

  test("T2-F28-04: zero retired StewardWorkflow or EngagementDashboard tabs remain in StewardIQ primary nav", () => {
    const stewardiq = WORKSPACES.find((w) => w.id === "stewardiq");
    assert.ok(stewardiq, "Expected stewardiq workspace");
    const retiredHrefs = new Set(["#/stewardship", "#/engagement", "#/steward-workflow", "#/engagements"]);
    for (const [href, label] of stewardiq.screens) {
      assert.equal(
        retiredHrefs.has(href),
        false,
        `Retired tab "${label}" (${href}) must not remain exposed in primary StewardIQ nav`,
      );
    }
  });
});

describe("Tier 2 — Client Overlay Zero-Division & Query Cache Failure Eviction", () => {
  test("T2-F29-01: Client Overlay with 0 holdings or 0 exceptions produces finite percentages (zero NaN)", async () => {
    const mod = await requireLibModule("clientOverlay.ts");
    const computePortal = resolveExport<
      (houseCases: readonly unknown[], exceptions: readonly unknown[]) => Record<string, unknown>
    >(
      mod,
      ["computeClientOverlaySummary", "buildClientPortalSummary", "computeHouseTruthReuse"],
      "ClientOverlay zero-division guard",
    );

    const emptySummary = computePortal([], []);
    for (const [k, v] of Object.entries(emptySummary)) {
      if (typeof v === "number") {
        assert.equal(Number.isFinite(v), true, `ClientOverlay metric "${k}" must be finite on 0 holdings (got ${v})`);
      }
    }

    const noExceptionSummary = computePortal([{ caseId: "c1" }], []);
    const reuse = Number(noExceptionSummary.houseTruthReusePct ?? noExceptionSummary.house_truth_reuse_pct ?? NaN);
    assert.equal(reuse, 100, "1 engagement with 0 exceptions must yield 100% House Truth reuse");
  });

  test("T2-F34-01: failed promise in shared query cache is evicted so subsequent retry executes fresh fetch", async () => {
    const mod = await requireLibModule("queryCache.ts");
    const createCache = resolveExport<() => Record<string, unknown>>(
      mod,
      ["createQueryCache", "createRequestDedupeCache", "createQueryDedupeCache"],
      "F34 query cache",
    );
    const cache = createCache();
    const fetchDeduped = resolveExport<
      <T>(key: string, fetcher: () => Promise<T>) => Promise<T>
    >(cache, ["getOrFetch", "fetch", "dedupe", "run"], "queryCache.getOrFetch");

    let attempts = 0;
    await assert.rejects(
      () =>
        fetchDeduped("listAllRuns", async () => {
          attempts += 1;
          throw new Error("transient network failure");
        }),
      /transient network failure/,
    );

    const recovered = await fetchDeduped("listAllRuns", async () => {
      attempts += 1;
      return { runs: [] };
    });
    assert.equal(attempts, 2, "Failed request must be evicted so next caller retries");
    assert.deepEqual(recovered, { runs: [] });
  });
});
