import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { redirectHash } from "../../src/lib/nav.ts";
import { WORKSPACES } from "../../src/lib/processes.ts";
import {
  CANONICAL_3_BARRIER_PILLARS,
  CANONICAL_3_BARRIER_REGIONS,
  CANONICAL_4_LAYER_B_FRAMEWORKS,
  CANONICAL_5_COALITION_ROLES,
  CANONICAL_6_LAYER_B_TOGGLES,
  CANONICAL_6_PROGRAMMES,
  CANONICAL_6_TRIAGE_CATEGORIES,
  CANONICAL_7_WORKSPACES,
  CANONICAL_LAYER_A_EXTERNAL_52_COLS,
  CANONICAL_LAYER_A_INTERNAL_53_COLS,
  COALITION_ROLE_MAX_INFLUENCE,
  SAMPLE_JDM_COVERAGE_GRAPH,
  SPOTLIGHT_ISSUERS,
  assertBarrierPolarityR8,
  assertEscalationWarningState,
  assertOpenApiRoute,
  assertStrictEurOnly,
  loadOpenApi,
  loadPackageVersions,
  loadZenWasmInNode,
  parseCsvLine,
  requireContextModule,
  requireLibModule,
  resolveExport,
  stringifyBarrierOutput,
} from "./helpers.ts";

describe("Tier 1 — F21: Portfolio Monitor Pure Logic, Redirects & OpenAPI", () => {
  test("T1-F21-01: computes 5 EUR KPIs deterministically with strict EUR formatting", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const computeKpis = resolveExport<(issuers: readonly unknown[], opts?: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["computePortfolioKpis", "computeKpis", "aggregateKpis", "calculateMonitorKpis"],
      "PortfolioMonitor KPI aggregator",
    );
    const formatEur = resolveExport<(amount: number) => string>(
      mod,
      ["formatEur", "formatCurrencyEur", "formatEurCompact"],
      "PortfolioMonitor EUR formatter",
    );

    const kpis = computeKpis(SPOTLIGHT_ISSUERS, { scope: "all" });
    assert.ok(kpis && typeof kpis === "object", "Expected KPI summary object");

    const totalEur = Number(
      kpis.aggregatedExposureEur ?? kpis.aggregated_exposure_eur ?? kpis.totalExposureEur ?? kpis.totalEur ?? 0,
    );
    const expectedTotal = SPOTLIGHT_ISSUERS.reduce((acc, row) => acc + row.aggregatedEur, 0);
    assert.equal(totalEur, expectedTotal, "Aggregated EUR exposure must equal exact sum across issuers");

    const hotspotCount = Number(
      kpis.criticalHotspotsCount ?? kpis.criticalHotspotCount ?? kpis.critical_hotspots_count ?? kpis.hotspotCount ?? -1,
    );
    // RWE (165M, 82), TotalEnergies (188M, 86), Glencore (118M, 88) meet >=105M & >=72
    assert.equal(hotspotCount, 3, "Expected exactly 3 critical hot-spots under default EUR 105M / composite 72 threshold");

    const formatted = formatEur(totalEur);
    assertStrictEurOnly(formatted, { requireEurMarker: true, label: "T1-F21-01 KPI EUR format" });
    assertStrictEurOnly(kpis, { label: "T1-F21-01 KPI payload" });
  });

  test("T1-F21-02: composes multi-dimensional slice & cross-filter and restores scope on clearCrossFilter", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const filterIssuers = resolveExport<(issuers: readonly unknown[], filters: Record<string, unknown>) => unknown[]>(
      mod,
      ["filterMonitorIssuers", "filterIssuers", "applyMonitorFilters", "sliceIssuers"],
      "PortfolioMonitor filter/slice function",
    );
    const clearCrossFilter = resolveExport<(state: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["clearCrossFilter", "resetCrossFilter"],
      "PortfolioMonitor clearCrossFilter",
    );

    const baseState = {
      portfolio: "eur_transition_eq",
      assetClass: "equity",
      hotspotsOnly: false,
      crossFilter: { dimension: "sector", value: "Power & Utilities" },
    };

    const filtered = filterIssuers(SPOTLIGHT_ISSUERS, baseState);
    assert.ok(filtered.length >= 1 && filtered.length < SPOTLIGHT_ISSUERS.length, "Cross-filter must narrow issuer set");

    const clearedState = clearCrossFilter(baseState);
    const restored = filterIssuers(SPOTLIGHT_ISSUERS, { ...clearedState, portfolio: "all", assetClass: "all" });
    assert.equal(restored.length, SPOTLIGHT_ISSUERS.length, "Clearing cross-filter must restore full issuer scope");
  });

  test("T1-F21-03: evaluates all 6 engagement programmes including norm_violations 1-5 severity mode", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const rankByProgramme = resolveExport<
      (issuers: readonly unknown[], programmeId: string) => Record<string, unknown>[]
    >(
      mod,
      ["rankByProgramme", "buildProgrammeRadar", "computeProgrammeGapRadar", "sortIssuersByProgramme"],
      "PortfolioMonitor 6-programme radar",
    );

    for (const prog of CANONICAL_6_PROGRAMMES) {
      const ranked = rankByProgramme(SPOTLIGHT_ISSUERS, prog);
      assert.ok(Array.isArray(ranked) && ranked.length > 0, `Expected non-empty radar series for programme "${prog}"`);
    }

    const normRanked = rankByProgramme(SPOTLIGHT_ISSUERS, "norm_violations");
    const topNorm = normRanked[0] as Record<string, unknown>;
    const topName = String(topNorm.issuerName ?? topNorm.issuer_name ?? topNorm.name ?? "");
    assert.equal(topName, "Glencore plc", "Glencore (severity 5/5) must rank #1 under norm_violations");
  });

  test("T1-F21-04: supports all 4 heatmap modes (with R8 regionBarrier) and all 5 Risk Ledger sort modes", async () => {
    const mod = await requireLibModule("portfolioMonitor.ts");
    const buildHeatmap = resolveExport<(issuers: readonly unknown[], mode: string) => Record<string, unknown>>(
      mod,
      ["buildHeatmap", "computeHeatmap", "buildMonitorHeatmap"],
      "PortfolioMonitor 4-mode heatmap",
    );
    const sortLedger = resolveExport<(issuers: readonly unknown[], sortBy: string) => Record<string, unknown>[]>(
      mod,
      ["sortRiskLedger", "sortLedger", "sortIssuers"],
      "PortfolioMonitor 5-mode ledger sort",
    );

    for (const mode of ["issuerPortfolio", "portfolioRisk", "sectorProgramme", "regionBarrier"]) {
      const matrix = buildHeatmap(SPOTLIGHT_ISSUERS, mode);
      assert.ok(matrix && typeof matrix === "object", `Heatmap mode "${mode}" must return structured matrix`);
    }

    for (const sortKey of ["composite", "exposure", "financedEmissions", "walkTalkGap", "waci"]) {
      const sorted = sortLedger(SPOTLIGHT_ISSUERS, sortKey);
      assert.equal(sorted.length, SPOTLIGHT_ISSUERS.length, `Ledger sort "${sortKey}" must preserve all rows`);
    }
  });

  test("T1-F21-05: legacy monitoring hashes redirect to Portfolio Monitor and OpenAPI exposes monitor/cli-chart/ledger.csv", () => {
    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/portfolio/monitor", "get");
    assertOpenApiRoute(oa, "/api/portfolio/cli-chart", "post");
    assertOpenApiRoute(oa, "/api/portfolio/ledger.csv", "get");

    for (const legacy of [
      "#/portfolio-monitoring/alerts",
      "#/portfolio-monitoring/companies",
      "#/portfolio-monitoring/ask",
    ]) {
      const target = redirectHash(legacy);
      assert.ok(target !== null, `Expected legacy hash "${legacy}" to redirect to Portfolio Monitor`);
      assert.ok(
        /monitor/i.test(target),
        `Expected legacy hash "${legacy}" redirect target "${target}" to point to Portfolio Monitor`,
      );
    }

    const dataHub = WORKSPACES.find((w) => w.id === "dataHub");
    assert.ok(dataHub, "Expected Data Hub workspace to exist");
    const holdingsPreserved =
      dataHub.screens.some(([href, label]) => /holding/i.test(href) || /holding/i.test(label)) ||
      dataHub.processes.some((p) => p.steps.some((s) => /holding/i.test(s.label) || s.sub === "holdings"));
    assert.equal(holdingsPreserved, true, "HoldingsIntake must remain preserved in Data Hub");
  });
});

describe("Tier 1 — F23: Selection Workbench Pure Logic & Lifecycle OpenAPI", () => {
  test("T1-F23-01: filters universe across all 6 queues and EUR/gap sliders with EUR-only output", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const filterQueue = resolveExport<
      (issuers: readonly unknown[], opts: Record<string, unknown>) => unknown[]
    >(
      mod,
      ["filterSelectionQueue", "filterCandidates", "filterUniverseByQueue", "screenCandidates"],
      "SelectionWorkbench 6-queue filter",
    );

    for (const queue of ["all", "inclusion", "continuation", "termination", "drifted", "staged"]) {
      const subset = filterQueue(SPOTLIGHT_ISSUERS, { queue, minEur: 0, minGap: 0 });
      assert.ok(Array.isArray(subset), `Queue "${queue}" must return an array`);
      assertStrictEurOnly(subset, { label: `T1-F23-01 queue=${queue}` });
    }

    const highEur = filterQueue(SPOTLIGHT_ISSUERS, { queue: "all", minEur: 120, minGap: 0 });
    assert.ok(
      highEur.length >= 2 && highEur.length < SPOTLIGHT_ISSUERS.length,
      "minEur=120M slider must filter out issuers below EUR 120M",
    );
  });

  test("T1-F23-02: projects live Bilateral capacity and financed-emissions delta prior to commit", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const computeCapacity = resolveExport<
      (issuers: readonly unknown[], drafts: Record<string, unknown>, maxSlots?: number) => Record<string, unknown>
    >(
      mod,
      ["computeCapacityProjection", "projectCapacityAndEmissions", "computeLiveCapacity", "calculateCapacityDelta"],
      "SelectionWorkbench live capacity & emissions delta",
    );

    const projection = computeCapacity(
      SPOTLIGHT_ISSUERS,
      {
        [SPOTLIGHT_ISSUERS[2].companyUuid]: { tier: "bilateral", actions: { climate: "INCLUDE" } },
        [SPOTLIGHT_ISSUERS[4].companyUuid]: { tier: "monitor", actions: { climate: "TERMINATE", norm_violations: "TERMINATE" } },
      },
      10,
    );

    const projBilateral = Number(projection.projBilateral ?? projection.projectedBilateral ?? -1);
    assert.ok(Number.isFinite(projBilateral) && projBilateral >= 0, "Expected finite projBilateral count");
    const emissionsDelta = Number(
      projection.emissionsDeltaPp ?? projection.coveredEmissionsDeltaPp ?? projection.deltaEmissionsPct ?? NaN,
    );
    assert.ok(Number.isFinite(emissionsDelta), "Expected finite financed-emissions coverage delta (pp)");
  });

  test("T1-F23-03: applyGoRulesProposal updates scope/actions and auto-drafts grounded EUR decision memo", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const applyProposal = resolveExport<
      (issuer: Record<string, unknown>, proposal: Record<string, unknown>) => Record<string, unknown>
    >(
      mod,
      ["applyGoRulesProposal", "applyPolicyProposal"],
      "SelectionWorkbench applyGoRulesProposal",
    );

    const draft = applyProposal(SPOTLIGHT_ISSUERS[2], {
      recommendedTier: "bilateral",
      recommendedInteractionClass: "Engagement",
      recommendedActions: { climate: "CONTINUE", nature: "INCLUDE" },
      policyVersion: "v2.5-rc1",
    });

    assert.equal(String(draft.tier ?? "").toLowerCase(), "bilateral");
    const memo = String(draft.rationaleMemo ?? draft.memo ?? "");
    assert.ok(memo.length > 10, "applyGoRulesProposal must generate a non-empty grounded decision memo");
    assertStrictEurOnly(memo, { label: "T1-F23-03 auto-drafted memo" });
  });

  test("T1-F23-04: Four-Eyes classifier mandates Four-Eyes for TERMINATE or Bilateral INCLUDE, analyst sign-off for Letter CONTINUE", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const requiresFourEyes = resolveExport<(draft: Record<string, unknown>) => boolean>(
      mod,
      ["requiresFourEyes", "isFourEyesRequired", "classifyFourEyes"],
      "SelectionWorkbench Four-Eyes classifier",
    );

    assert.equal(
      requiresFourEyes({ tier: "bilateral", actions: { nature: "INCLUDE" } }),
      true,
      "Bilateral INCLUDE must require Four-Eyes",
    );
    assert.equal(
      requiresFourEyes({ tier: "letter", actions: { climate: "TERMINATE" } }),
      true,
      "Any TERMINATE action must require Four-Eyes regardless of tier",
    );
    assert.equal(
      requiresFourEyes({ tier: "letter", actions: { climate: "CONTINUE" } }),
      false,
      "Letter tier CONTINUE alone must be eligible for analyst sign-off",
    );
  });

  test("T1-F23-05: batch commit promotes checked SMART expectations, appends immutable history & matches Lifecycle OpenAPI", async () => {
    const mod = await requireLibModule("selectionWorkbench.ts");
    const commitBatch = resolveExport<
      (state: Record<string, unknown>) => Record<string, unknown>
    >(
      mod,
      ["commitStagedBatch", "ratifyStagedBatch", "applyBatchRatification"],
      "SelectionWorkbench batch commit",
    );

    const result = commitBatch({
      staged: [
        {
          companyUuid: SPOTLIGHT_ISSUERS[0].companyUuid,
          tier: "bilateral",
          actions: { nature: "INCLUDE" },
          promotedExpectationIds: ["EXP-NAT-01", "EXP-NAT-02"],
        },
        {
          companyUuid: SPOTLIGHT_ISSUERS[3].companyUuid,
          tier: "letter",
          actions: { supply_chain: "TERMINATE" },
          exitReason: "objectives_met",
          promotedExpectationIds: [],
        },
      ],
      lifecycleHistory: [],
    });

    const history = (result.lifecycleHistory ?? result.history ?? []) as unknown[];
    assert.ok(history.length >= 2, "Batch commit must append immutable lifecycle history entries");
    const remainingStaged = (result.staged ?? []) as unknown[];
    assert.equal(remainingStaged.length, 0, "Batch commit must clear staged queue");

    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/stewardship/lifecycle/candidates", "get");
    assertOpenApiRoute(oa, "/api/stewardship/lifecycle/capacity", "get");
    assertOpenApiRoute(oa, "/api/stewardship/lifecycle/batch-ratify", "post");
  });
});

describe("Tier 1 — F24 & F25: Issuer War-Room Header, R8 Barriers, 5-Tab Workbench & OpenAPI", () => {
  test("T1-F24-01: formats War-Room header, VOICE eligibility, canonical 5-value coalition role caps & 6-step ladder", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const buildHeader = resolveExport<(issuer: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["buildWarRoomHeader", "formatWarRoomHeader", "getVoiceEligibilityBadge"],
      "IssuerWarRoom header & VOICE eligibility formatter",
    );
    const getRoleCap = resolveExport<(role: string) => number>(
      mod,
      ["getMaxAllowedInfluence", "getCoalitionRoleCap", "coalitionRoleMaxInfluence"],
      "IssuerWarRoom coalition role cap",
    );
    const buildLadder = resolveExport<(step: number) => Record<string, unknown>>(
      mod,
      ["buildEscalationLadder", "formatEscalationLadder", "getEscalationStepState"],
      "IssuerWarRoom 6-step escalation ladder",
    );

    const engHeader = buildHeader(SPOTLIGHT_ISSUERS[0]);
    const dlgHeader = buildHeader(SPOTLIGHT_ISSUERS[5]);
    assert.match(JSON.stringify(engHeader), /eligible|engagement/i);
    assert.match(JSON.stringify(dlgHeader), /excluded|dialogue/i);

    for (const role of CANONICAL_5_COALITION_ROLES) {
      assert.equal(
        getRoleCap(role),
        COALITION_ROLE_MAX_INFLUENCE[role],
        `Coalition role "${role}" must map to max_allowed_influence=${COALITION_ROLE_MAX_INFLUENCE[role]}`,
      );
    }

    const step3 = buildLadder(3);
    assertEscalationWarningState(step3, "T1-F24-01 step 3");
  });

  test("T1-F24-02: R8 barrier polarity formatter preserves H=High Feasibility and L=Low Feasibility across EU/US/China", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const formatBarrier = resolveExport<(rating: "H" | "M" | "L", region?: string, pillar?: string) => unknown>(
      mod,
      ["formatBarrierRating", "formatTransitionBarrier", "describeBarrierRating", "getBarrierPolarityLabel"],
      "IssuerWarRoom R8 barrier polarity formatter",
    );

    for (const region of CANONICAL_3_BARRIER_REGIONS) {
      for (const pillar of CANONICAL_3_BARRIER_PILLARS) {
        for (const rating of ["H", "M", "L"] as const) {
          const formatted = formatBarrier(rating, region, pillar);
          assertBarrierPolarityR8(rating, stringifyBarrierOutput(formatted));
        }
      }
    }
  });

  test("T1-F24-03: renders 6 interactive Programme chips including candidate No Data state & multi-source badges", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const buildChips = resolveExport<(issuer: Record<string, unknown>) => Record<string, unknown>[]>(
      mod,
      ["buildProgrammeChips", "getProgrammeChipStates", "formatProgrammeChips"],
      "IssuerWarRoom 6 programme chips",
    );

    const chips = buildChips(SPOTLIGHT_ISSUERS[0]);
    assert.equal(chips.length, CANONICAL_6_PROGRAMMES.length, "War-Room must expose all 6 canonical programme chips");
    const ids = chips.map((c) => String(c.programmeId ?? c.programme_id ?? c.id ?? ""));
    for (const expectedId of CANONICAL_6_PROGRAMMES) {
      assert.ok(ids.includes(expectedId), `Missing programme chip "${expectedId}"`);
    }
  });

  test("T1-F25-01: exposes 5-tab Action Workbench contract (Watchdog, VOICE Triad, Conflict Shield, Sparring, Pocket Brief)", async () => {
    const mod = await requireLibModule("issuerWarRoom.ts");
    const tabs = resolveExport<readonly unknown[]>(
      mod,
      ["WAR_ROOM_TABS", "ACTION_WORKBENCH_TABS", "WORKBENCH_TABS"],
      "IssuerWarRoom 5 action workbench tabs",
    );
    assert.equal(tabs.length, 5, "Issuer War-Room must expose exactly 5 Action Workbench tabs");
    const joined = JSON.stringify(tabs).toLowerCase();
    for (const keyword of ["watchdog", "voice", "conflict", "sparring", "brief"]) {
      assert.ok(joined.includes(keyword), `Expected War-Room 5-tab workbench to include "${keyword}" tab`);
    }
  });

  test("T1-F25-02: OpenAPI defines War-Room, VOICE, Ballot Override, E6 Outreach Email & Zero-Form Capture contracts", () => {
    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/stewardship/issuers/{company_uuid}/warroom", "get");
    assertOpenApiRoute(oa, "/api/stewardship/issuers/{company_uuid}/sector-barriers", "get");
    assertOpenApiRoute(oa, "/api/stewardship/issuers/{company_uuid}/history", "get");
    assertOpenApiRoute(oa, "/api/stewardship/voice/assessments", "post");
    assertOpenApiRoute(oa, "/api/stewardship/voice/{assessment_id}/validate", "post");
    assertOpenApiRoute(oa, "/api/stewardship/issuers/{company_uuid}/ballots/{item_id}/override", "post");
    assertOpenApiRoute(oa, "/api/stewardship/issuers/{company_uuid}/outreach-email/ratify", "post");
    assertOpenApiRoute(oa, "/api/stewardship/capture/extract", "post");
    assertOpenApiRoute(oa, "/api/stewardship/capture/commit", "post");
  });
});

describe("Tier 1 — F26: Triage Inbox Pure Logic, Keyboard Shortcuts, Proxy Mode & Evidence OpenAPI", () => {
  test("T1-F26-01: supports all 6 checkpoint categories with Walk-vs-Talk gap indicator", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const categories = resolveExport<readonly unknown[]>(
      mod,
      ["TRIAGE_CATEGORIES", "CHECKPOINT_CATEGORIES", "TRIAGE_CHECKPOINT_TYPES"],
      "TriageInbox 6 checkpoint categories",
    );
    assert.equal(categories.length, CANONICAL_6_TRIAGE_CATEGORIES.length, "Expected exactly 6 triage checkpoint categories");
    const text = JSON.stringify(categories).toLowerCase();
    for (const expected of ["broken", "proxy", "voice", "outreach", "sla", "capture"]) {
      assert.ok(text.includes(expected), `Expected Triage categories to cover "${expected}"`);
    }
  });

  test("T1-F26-02: keyboard shortcuts J/K wrap selection, A triggers primary ratify on pending, Esc closes drawers", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const handleKey = resolveExport<(event: Record<string, unknown>, state: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["handleTriageShortcut", "handleTriageKeyDown", "reduceTriageKey", "resolveTriageShortcut"],
      "TriageInbox keyboard shortcut handler",
    );

    const items = [
      { id: "t-1", status: "pending", proxyRelevant: true },
      { id: "t-2", status: "pending", proxyRelevant: false },
    ];
    const next = handleKey({ key: "j", target: { tagName: "BODY" } }, { items, selectedIndex: 1, filter: "pending" });
    assert.equal(next.selectedIndex ?? next.nextIndex, 0, "J must wrap from last item back to index 0");

    const prev = handleKey({ key: "k", target: { tagName: "BODY" } }, { items, selectedIndex: 0, filter: "pending" });
    assert.equal(prev.selectedIndex ?? prev.nextIndex, 1, "K must wrap from index 0 to last item");

    const ratify = handleKey({ key: "a", target: { tagName: "BODY" } }, { items, selectedIndex: 0, filter: "pending" });
    assert.match(JSON.stringify(ratify), /ratify|primary|t-1/i, "A on pending tab must dispatch primary ratification");

    const esc = handleKey({ key: "Escape", target: { tagName: "BODY" } }, { items, selectedIndex: 0, filter: "pending", modalOpen: true });
    assert.match(JSON.stringify(esc), /close|false|null/i, "Esc must close open drawers/modals");
    assert.notEqual(esc.modalOpen, true, "Esc must not leave modalOpen=true");
  });

  test("T1-F26-03: Inbox Zero KPI transitions from amber CHECKPOINTS to green ALL CLEAR at 0 pending", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const computeKpis = resolveExport<(items: readonly unknown[]) => Record<string, unknown>>(
      mod,
      ["computeTriageKpis", "getInboxZeroState", "buildTriageKpis"],
      "TriageInbox KPI & Inbox Zero calculator",
    );

    const pendingKpi = computeKpis([{ id: "t-1", status: "pending" }]);
    assert.match(JSON.stringify(pendingKpi), /amber|warn|checkpoint/i, "Non-zero pending queue must display amber CHECKPOINTS tone");

    const zeroKpi = computeKpis([{ id: "t-1", status: "ratified" }]);
    assert.match(JSON.stringify(zeroKpi), /green|clear|success/i, "Zero pending queue must transition to green ALL CLEAR");
  });

  test("T1-F26-04: Proxy Season Focus Mode filters queue strictly to proxyRelevant items", async () => {
    const mod = await requireLibModule("triageInbox.ts");
    const filterQueue = resolveExport<(items: readonly unknown[], opts: Record<string, unknown>) => unknown[]>(
      mod,
      ["filterTriageItems", "filterTriageQueue", "selectVisibleTriageItems"],
      "TriageInbox Proxy Season filter",
    );

    const items = [
      { id: "t-1", status: "pending", proxyRelevant: true, category: "Proxy Conflict Shield" },
      { id: "t-2", status: "pending", proxyRelevant: false, category: "VOICE L3+ Validation" },
      { id: "t-3", status: "pending", proxyRelevant: true, category: "SLA Stall Trigger" },
    ];
    const proxyOnly = filterQueue(items, { status: "pending", proxyMode: true, proxyOnly: true });
    assert.equal(proxyOnly.length, 2, "Proxy Season Focus Mode must retain only proxy-relevant checkpoints");
  });

  test("T1-F26-05: OpenAPI defines Studio Summary, Triage Queue/Ratify, Audit Log & Evidence Drawer routes", () => {
    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/stewardship/studio/summary", "get");
    assertOpenApiRoute(oa, "/api/stewardship/triage", "get");
    assertOpenApiRoute(oa, "/api/stewardship/triage/{item_id}/ratify", "post");
    assertOpenApiRoute(oa, "/api/stewardship/audit-log", "get");
    assertOpenApiRoute(oa, "/api/evidence/{evidence_id}", "get");
  });
});

describe("Tier 1 — F27: Policy Simulator, GoRules ZEN 2.0.2 Lockstep & WASM Parity", () => {
  test("T1-F27-01: enforces exact zen-engine 2.0.2 version lockstep across frontend/package.json and backend/pyproject.toml", () => {
    const audit = loadPackageVersions();
    assert.equal(
      audit.frontendZenVersion,
      "2.0.2",
      `Expected frontend @gorules/zen-engine-wasm32-wasi to be pinned exactly to 2.0.2, got "${audit.frontendZenVersion}"`,
    );
    assert.equal(
      audit.backendZenSpec,
      "zen-engine==2.0.2",
      `Expected backend pyproject.toml to pin zen-engine==2.0.2, got "${audit.backendZenSpec}"`,
    );
    assert.equal(audit.lockstepMatch, true, "Frontend WASM and Backend Python ZEN versions must be in exact 2.0.2 lockstep");
  });

  test("T1-F27-02: evaluates real JDM coverage graph directly in Node via @gorules/zen-engine-wasm32-wasi@2.0.2", async () => {
    const zen = await loadZenWasmInNode();
    assert.equal(zen.engineVersion, "2.0.2");

    const bilateralEsc = await zen.evaluate(SAMPLE_JDM_COVERAGE_GRAPH, {
      exposure_eur_m: 165,
      composite_risk: 82,
      walk_talk_gap: 28,
      escalation_step: 3,
    });
    assert.equal(bilateralEsc.tier, "bilateral");
    assert.equal(bilateralEsc.trigger_flag, true);
    assert.equal(bilateralEsc.chair_vote_flag, true);

    const letterRes = await zen.evaluate(SAMPLE_JDM_COVERAGE_GRAPH, {
      exposure_eur_m: 40,
      composite_risk: 58,
      walk_talk_gap: 10,
      escalation_step: 1,
    });
    assert.equal(letterRes.tier, "letter");
    assert.equal(letterRes.chair_vote_flag, false);

    const monitorRes = await zen.evaluate(SAMPLE_JDM_COVERAGE_GRAPH, {
      exposure_eur_m: 12,
      composite_risk: 35,
      walk_talk_gap: 4,
      escalation_step: 1,
    });
    assert.equal(monitorRes.tier, "monitor");
  });

  test("T1-F27-03: policySimulator.ts supports all 5 parameter controls, 4 blast-radius KPIs & resetSimulator", async () => {
    const mod = await requireLibModule("policySimulator.ts");
    const simulate = resolveExport<
      (issuers: readonly unknown[], params: Record<string, unknown>) => Record<string, unknown>
    >(
      mod,
      ["simulatePolicy", "runPolicySimulation", "evaluatePolicyWhatIf"],
      "PolicySimulator deterministic simulator",
    );
    const resetSimulator = resolveExport<() => Record<string, unknown>>(
      mod,
      ["resetSimulator", "getBaselinePolicyParams", "defaultPolicyParams"],
      "PolicySimulator resetSimulator",
    );

    const baseline = resetSimulator();
    const baseOut = simulate(SPOTLIGHT_ISSUERS, baseline);
    assert.equal(Number(baseOut.tiersFlipped ?? baseOut.tiers_flipped ?? -1), 0, "Baseline params must produce 0 flipped tiers");

    const simOut = simulate(SPOTLIGHT_ISSUERS, {
      ...baseline,
      aum: 50,
      sla: 45,
      gap: 15,
      chairRule: true,
      capexRule: true,
    });
    assert.ok(Number(simOut.tiersFlipped ?? simOut.tiers_flipped ?? 0) >= 1, "Tightening AUM/CapEx must flip at least 1 tier");
    assertStrictEurOnly(simOut, { label: "T1-F27-03 simulation output" });
  });

  test("T1-F27-04: OpenAPI defines Policy Simulator simulate, stage-draft & activate endpoints", () => {
    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/stewardship/policies/simulate", "post");
    assertOpenApiRoute(oa, "/api/stewardship/policies/stage-draft", "post");
    assertOpenApiRoute(oa, "/api/stewardship/policies/{policy_id}/activate", "post");
  });
});

describe("Tier 1 — F28: 7-Workspace Navigation Consolidation & Legacy Redirects", () => {
  test("T1-F28-01: exposes exact 7 consolidated StewardIQ workspaces in canonical order", () => {
    const stewardiq = WORKSPACES.find((w) => w.id === "stewardiq");
    assert.ok(stewardiq, "Expected stewardiq workspace in processes.ts");

    const labels = stewardiq.screens.map(([, label]) => label);
    const matchedOrder = CANONICAL_7_WORKSPACES.map((expected) =>
      labels.findIndex((l) => l.toLowerCase() === expected.toLowerCase()),
    );

    for (let i = 0; i < CANONICAL_7_WORKSPACES.length; i += 1) {
      assert.notEqual(
        matchedOrder[i],
        -1,
        `Expected consolidated StewardIQ workspace "${CANONICAL_7_WORKSPACES[i]}" in processes.ts screens (found: ${labels.join(", ")})`,
      );
      if (i > 0) {
        assert.ok(
          matchedOrder[i] > matchedOrder[i - 1],
          `Expected "${CANONICAL_7_WORKSPACES[i]}" after "${CANONICAL_7_WORKSPACES[i - 1]}" in canonical order`,
        );
      }
    }
  });

  test("T1-F28-02: redirects retired StewardWorkflow hashes to mapped StewardIQ workspaces", () => {
    for (const retired of ["#/stewardship", "#/stewardship/monitoring", "#/stewardship/selection", "#/steward-workflow"]) {
      const target = redirectHash(retired);
      assert.ok(
        target !== null && target !== retired,
        `Expected retired StewardWorkflow hash "${retired}" to redirect via nav.ts redirectHash()`,
      );
    }
  });

  test("T1-F28-03: redirects retired EngagementDashboard & overlapping Risk Monitoring sub-tabs", () => {
    for (const retired of [
      "#/engagement",
      "#/engagements",
      "#/portfolio-monitoring/alerts",
      "#/portfolio-monitoring/companies",
      "#/portfolio-monitoring/ask",
    ]) {
      const target = redirectHash(retired);
      assert.ok(
        target !== null && target !== retired,
        `Expected retired hash "${retired}" to redirect cleanly via nav.ts redirectHash()`,
      );
    }
  });

  test("T1-F28-04: preserves HoldingsIntake in Data Hub and Proxy Voting + RFP Answers links", () => {
    const stewardiq = WORKSPACES.find((w) => w.id === "stewardiq");
    const dataHub = WORKSPACES.find((w) => w.id === "dataHub");
    assert.ok(stewardiq && dataHub);

    assert.equal(
      stewardiq.screens.some(([h, l]) => h === "#/voting" || /proxy voting/i.test(l)),
      true,
      "Proxy Voting must remain linked",
    );
    assert.equal(
      stewardiq.screens.some(([h, l]) => h === "#/rfp" && l === "RFP Answers"),
      true,
      "RFP Answers must remain linked",
    );
    assert.equal(
      dataHub.screens.some(([h, l]) => /holding/i.test(h) || /holding/i.test(l)) ||
        dataHub.processes.some((p) => p.steps.some((s) => s.sub === "holdings")),
      true,
      "HoldingsIntake must remain preserved in Data Hub",
    );
  });

  test("T1-F28-05: canonical StewardIQ workspace hashes pass redirectHash unchanged (no loop)", () => {
    const stewardiq = WORKSPACES.find((w) => w.id === "stewardiq");
    assert.ok(stewardiq);
    for (const [href] of stewardiq.screens) {
      assert.equal(
        redirectHash(href),
        null,
        `Active StewardIQ screen "${href}" must not redirect (found loop/redirect)`,
      );
    }
  });
});

describe("Tier 1 — F29: Client Overlay, Global Mandate Switcher & Regulatory Packets", () => {
  test("T1-F29-01: MandateContext & switcher propagate house -> nordic -> ukdb -> house and amber overlay dot", async () => {
    const ctxMod = await requireContextModule("MandateContext.tsx");
    assert.ok(
      Object.keys(ctxMod).length > 0,
      "Expected MandateContext.tsx to export mandate provider/hook symbols",
    );

    const mod = await requireLibModule("clientOverlay.ts");
    const switchMandate = resolveExport<(state: Record<string, unknown>, mandateId: string) => Record<string, unknown>>(
      mod,
      ["switchMandate", "selectMandate", "applyMandateSelection", "createMandateState"],
      "ClientOverlay mandate switcher reducer",
    );

    const houseState = switchMandate({}, "house");
    assert.equal(Boolean(houseState.isClientOverlay ?? houseState.showOverlayDot ?? false), false);

    const nordicState = switchMandate(houseState, "nordic");
    assert.equal(Boolean(nordicState.isClientOverlay ?? nordicState.showOverlayDot ?? false), true);

    const ukdbState = switchMandate(nordicState, "ukdb");
    assert.equal(Boolean(ukdbState.isClientOverlay ?? ukdbState.showOverlayDot ?? false), true);

    const backToHouse = switchMandate(ukdbState, "house");
    assert.equal(Boolean(backToHouse.isClientOverlay ?? backToHouse.showOverlayDot ?? false), false);
  });

  test("T1-F29-02: formats R6 zero-duplication Client Overlay exceptions & computes House Truth reuse %", async () => {
    const mod = await requireLibModule("clientOverlay.ts");
    const computePortal = resolveExport<
      (houseCases: readonly unknown[], exceptions: readonly unknown[]) => Record<string, unknown>
    >(
      mod,
      ["computeClientOverlaySummary", "buildClientPortalSummary", "computeHouseTruthReuse"],
      "ClientOverlay R6 reuse calculator",
    );

    const summary = computePortal(
      [{ caseId: "c1" }, { caseId: "c2" }, { caseId: "c3" }, { caseId: "c4" }],
      [{ caseId: "c1", kind: "escalation_higher", clientPosition: "30d SLA" }],
    );
    const reusePct = Number(summary.houseTruthReusePct ?? summary.house_truth_reuse_pct ?? -1);
    assert.ok(reusePct >= 75 && reusePct <= 100, `Expected House Truth reuse % in [75, 100], got ${reusePct}`);
    assertStrictEurOnly(summary, { label: "T1-F29-02 ClientOverlay summary" });
  });

  test("T1-F29-03: computes deterministic Counterfactual Outcome Attribution alpha_pp = engaged_pct - control_pct", async () => {
    const mod = await requireLibModule("clientOverlay.ts");
    const computeAlpha = resolveExport<
      (metrics: readonly { metric: string; engagedPct: number; controlPct: number }[]) => Record<string, unknown>[]
    >(
      mod,
      ["computeCounterfactualAttribution", "computeCounterfactualAlpha", "buildCounterfactualSeries"],
      "ClientOverlay counterfactual alpha",
    );

    const rows = computeAlpha([
      { metric: "SBTi Adoption", engagedPct: 68.5, controlPct: 41.0 },
      { metric: "Scope 3 Disclosure", engagedPct: 82.0, controlPct: 55.5 },
    ]);
    assert.equal(rows.length, 2);
    assert.equal(Number(rows[0].alphaPp ?? rows[0].alpha_pp), 27.5);
    assert.equal(Number(rows[1].alphaPp ?? rows[1].alpha_pp), 26.5);
  });

  test("T1-F29-04: OpenAPI defines mandates, client portal & UKSC/SRD II/SFDR regulatory export routes", () => {
    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/stewardship/mandates", "get");
    assertOpenApiRoute(oa, "/api/stewardship/clients/{client_id}/portal", "get");
    assertOpenApiRoute(oa, "/api/stewardship/clients/{client_id}/export-packet", "post");
  });
});

describe("Tier 1 — F30 & F31: Dual-Layer FIR VOICE Reporting, E8 Style Gate & OpenAPI", () => {
  test("T1-F30-01: Layer A schema & CSV exporter match exact 52 external vs 53 internal audit columns", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const exportCsv = resolveExport<
      (rows: readonly Record<string, unknown>[], audience: "external" | "internal_audit") => string
    >(
      mod,
      ["exportLayerACsv", "buildLayerACsv", "serializeLayerACsv"],
      "StewardshipReporting Layer A CSV serializer",
    );

    const extCsv = exportCsv([], "external");
    const extHeaders = parseCsvLine(extCsv.trim().split(/\r?\n/)[0] ?? "");
    assert.equal(
      extHeaders.length,
      CANONICAL_LAYER_A_EXTERNAL_52_COLS.length,
      `External Layer A CSV must have exact 52 columns (got ${extHeaders.length})`,
    );

    const intCsv = exportCsv([], "internal_audit");
    const intHeaders = parseCsvLine(intCsv.trim().split(/\r?\n/)[0] ?? "");
    assert.equal(
      intHeaders.length,
      CANONICAL_LAYER_A_INTERNAL_53_COLS.length,
      `Internal Audit Layer A CSV must have exact 53 columns (got ${intHeaders.length})`,
    );
    assert.ok(intHeaders.includes("proposed_influence_level"), "Internal Audit CSV must include proposed_influence_level");
  });

  test("T1-F30-02: computes 5 deterministic zero-LLM VOICE KPIs excluding held L3+ and Routine Dialogues from mean", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const computeVoiceKpis = resolveExport<(rows: readonly Record<string, unknown>[]) => Record<string, unknown>>(
      mod,
      ["computeVoiceKpis", "computeLayerAKpis", "calculateVoiceKpis"],
      "StewardshipReporting 5 zero-LLM VOICE KPIs",
    );

    const kpis = computeVoiceKpis([
      { voice_eligible: true, reportable_influence_level: 4, validation_status: "Approved", derived_voice_category: "Transformation" },
      { voice_eligible: true, reportable_influence_level: 2, validation_status: "Not Required", derived_voice_category: "Signal" },
      { voice_eligible: true, reportable_influence_level: null, proposed_influence_level: 4, validation_status: "Pending Review", derived_voice_category: "Pending Assessment" },
      { voice_eligible: false, reportable_influence_level: null, validation_status: "Unscored", derived_voice_category: "N/A (Dialogue)" },
    ]);

    const mean = Number(kpis.meanReportableScore ?? kpis.mean_reportable_score ?? NaN);
    assert.equal(mean, 3, "Mean reportable score must average only approved reportable rows ((4+2)/2 = 3.0)");
    const heldCount = Number(kpis.heldL3PlusCount ?? kpis.held_l3_plus_count ?? -1);
    assert.equal(heldCount, 1, "Expected held_l3_plus_count === 1");
    const dlgCount = Number(kpis.excludedDialoguesCount ?? kpis.excluded_dialogues_count ?? -1);
    assert.equal(dlgCount, 1, "Expected excluded_dialogues_count === 1");
  });

  test("T1-F30-03: builds expandable 4-block Derivation Proof for Layer A rows", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const buildProof = resolveExport<(row: Record<string, unknown>) => Record<string, unknown>>(
      mod,
      ["buildDerivationProof", "buildLayerADerivationProof", "formatDerivationProof"],
      "StewardshipReporting 4-block Derivation Proof",
    );

    const proof = buildProof({
      issuer_name: "RWE AG",
      voice_eligible: true,
      coalition_role: "Lead Engager",
      max_allowed_influence_cap: 5,
      total_activities: 6,
      linked_votes_count: 2,
      sec_npx_accessions: "0001021408-24-004974",
      triad_investor_outputs: "Submitted CapEx transition asks",
      triad_company_acknowledgment: "CFO acknowledged coal phase-out timetable",
      triad_verifiable_outcomes: "Published FY25 lignite CapEx breakdown",
      external_confounders: "German coal exit legislation",
      validation_status: "Approved",
      reportable_influence_level: 4,
      derived_voice_category: "Transformation",
      voice_derivation_formula: "voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation",
    });
    const blocks = (proof.blocks ?? proof.sections ?? Object.values(proof)) as unknown[];
    assert.ok(blocks.length >= 4, "Derivation proof must expose all 4 structured audit blocks");
  });

  test("T1-F31-01: supports all 4 Layer B frameworks and all 6 independent history/privacy toggles", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const frameworks = resolveExport<readonly unknown[]>(
      mod,
      ["LAYER_B_FRAMEWORKS", "REPORT_FRAMEWORKS", "NARRATIVE_FRAMEWORKS"],
      "StewardshipReporting 4 Layer B frameworks",
    );
    const toggles = resolveExport<readonly unknown[]>(
      mod,
      ["LAYER_B_TOGGLES", "REPORT_TOGGLES", "NARRATIVE_TOGGLES"],
      "StewardshipReporting 6 Layer B toggles",
    );

    assert.equal(frameworks.length, CANONICAL_4_LAYER_B_FRAMEWORKS.length);
    const fwText = JSON.stringify(frameworks).toLowerCase();
    for (const fw of CANONICAL_4_LAYER_B_FRAMEWORKS) {
      assert.ok(fwText.includes(fw) || fwText.includes(fw.replace("_", " ")), `Missing Layer B framework "${fw}"`);
    }

    assert.equal(toggles.length, CANONICAL_6_LAYER_B_TOGGLES.length);
    const tgText = JSON.stringify(toggles).toLowerCase();
    for (const key of ["engagement", "voting", "escalation", "triad", "benchmark", "anonym"]) {
      assert.ok(tgText.includes(key), `Missing Layer B toggle matching "${key}"`);
    }
  });

  test("T1-F31-02: E8 Style Check gate & OpenAPI routes for Dual-Layer Reporting", async () => {
    const mod = await requireLibModule("stewardshipReporting.ts");
    const canRatify = resolveExport<(flags: readonly unknown[], role: string) => boolean>(
      mod,
      ["canRatifyLayerB", "canRatifyNarrative", "isLayerBRatifiable"],
      "StewardshipReporting E8 canRatifyLayerB",
    );

    assert.equal(canRatify([], "approver"), true, "Approver with 0 E8 flags must be allowed to ratify Layer B");
    assert.equal(
      canRatify([{ category: "overclaiming", phrase: "forced management to guarantee" }], "approver"),
      false,
      "Uncleared E8 flag must hard-block Layer B ratification",
    );

    const oa = loadOpenApi();
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-a", "get");
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-a.csv", "get");
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-a.pdf", "get");
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-b", "post");
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-b/style-check", "post");
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-b/ratify", "post");
    assertOpenApiRoute(oa, "/api/stewardship/reporting/layer-b/export", "post");
  });
});

describe("Tier 1 — F34: Frontend Shared Request Deduplication Cache", () => {
  test("T1-F34-01: deduplicates concurrent identical getWaiting/listAllRuns bursts and invalidates on mutation", async () => {
    const mod = await requireLibModule("queryCache.ts");
    const createCache = resolveExport<() => Record<string, unknown>>(
      mod,
      ["createQueryCache", "createRequestDedupeCache", "createQueryDedupeCache"],
      "F34 frontend query deduplication cache",
    );

    const cache = createCache();
    const fetchDeduped = resolveExport<
      <T>(key: string, fetcher: () => Promise<T>) => Promise<T>
    >(cache, ["getOrFetch", "fetch", "dedupe", "run"], "queryCache.getOrFetch");
    const invalidate = resolveExport<(keyPrefix?: string) => void>(
      cache,
      ["invalidate", "clear", "evict"],
      "queryCache.invalidate",
    );

    let calls = 0;
    const loader = async () => {
      calls += 1;
      await Promise.resolve();
      return { waiting: 5, call: calls };
    };

    const [a, b, c] = await Promise.all([
      fetchDeduped("getWaiting", loader),
      fetchDeduped("getWaiting", loader),
      fetchDeduped("getWaiting", loader),
    ]);
    assert.equal(calls, 1, "3 concurrent getWaiting() bursts must deduplicate to exactly 1 underlying call");
    assert.deepEqual(a, b);
    assert.deepEqual(b, c);

    invalidate("getWaiting");
    const afterMutation = await fetchDeduped("getWaiting", loader);
    assert.equal(calls, 2, "Mutation invalidation must trigger a fresh fetch");
    assert.equal(afterMutation.call, 2);
  });
});
