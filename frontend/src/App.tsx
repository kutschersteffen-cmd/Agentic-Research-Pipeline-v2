import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { HashRouter, useLocation, useNavigate } from "react-router-dom";
import { canLeave } from "./lib/leaveGuard";
import { HomePage } from "./pages/Home";
import { Inbox } from "./pages/Inbox";
import { ProcessBar } from "./pages/ProcessHub";
import { WorkbenchOverview } from "./pages/WorkbenchOverview";
import { WorkspacePage } from "./pages/WorkspacePage";
import { singleFlight } from "./lib/argusFlow";
import { WORKSPACES, workspaceOfProcess, type WorkspaceId } from "./lib/processes";
import { STAGE_TABS } from "./pages/steward/common";
import { SUB_TABS as RISK_TABS } from "./lib/subTabs";
import { CommandPalette } from "./components/CommandPalette";
import { paletteItems, runItem, type PaletteItem } from "./lib/commandPalette";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { dropRadar } from "./lib/useRadar";
import { agentParams, agentSelection, ctrlJTarget } from "./lib/agent";
import { useMe } from "./lib/reviewer";
import { ListPane } from "./components/workbench/ListPane";
import { RunsList } from "./components/workbench/RunsList";
import { FlowStepList } from "./components/workbench/FlowStepList";
import { StewardIQList } from "./components/workbench/StewardIQList";
import { ThemeLabList } from "./components/workbench/ThemeLabList";
import { PortfolioListPane } from "./components/workbench/PortfolioListPane";
import { ArgusMeridianShell } from "./components/argus_workbench/ArgusMeridianShell";
import { Rail } from "./components/workbench/Rail";
import { ASK_KEY, INBOX_KEYS, REVIEW_KEYS } from "./lib/keys";
import { areaOf, listOf } from "./lib/workbench";
import { computeStatusDots } from "./lib/workbenchGuidance";
import { SlotListPane } from "./components/workbench/ListSlot";
import { useInboxCount } from "./lib/useInbox";
import { ContextPanel } from "./components/ContextPanel";
import { ScreenTitleContext } from "./lib/screenTitle";
import { useNarrow } from "./lib/useNarrow";
import { PanelHideContext, PanelSelectionContext, PanelShownContext, PanelShowContext, useContextPanel } from "./lib/contextPanel";
import { AskPanelContext, useAskChat } from "./lib/useAskChat";
import { ARGUS_SCREENS } from "./lib/sidebar";
import type { RunManifest, SchemaRef } from "./types";
import { useRunBeat } from "./lib/runList";
import { runListQuery } from "./lib/sharedQueries";
import { createQueryClient, queryKeys } from "./lib/queryClient";
import { entryTab, redirectHash, safeDecode } from "./lib/nav";
import { Landing } from "./pages/Landing";
import { ArgusFlow, ArgusGlasbox, ArgusInspector, ArgusLedger, ArgusReview, ArgusRunPage, ArgusRunSuggestions, ArgusNew, ArgusSettings, ArgusView, DeskChat, DeskStart, RatingsRoute, openNewFlow } from "./features/argus";
import {
  Engagements,
  Issuer360,
  ProxyBeacon,
  WhatIf,
  StewardCockpit,
  StewardWorkflow,
} from "./features/stewardiq";
import { PortfolioPage, PortfolioRiskMonitoringTool, Portfolios, TransitionBarrierAssessment, TransitionWorkbench } from "./features/transition";
import {
  AuthorityTaxonomyRun,
  DesignStrategy,
  EmergingThemesDetector,
  TaxonomyLibrary,
  TaxonomyStepper,
  ThemeBuilder,
  ThemeGraph,
  ThemeDossiers,
  ValueChainExplorer,
  Drivers,
  DriverPage,
  MatchReview,
  MatchRun,
  ThemeLab,
  ThemeNew,
  ThemeLabResearch,
} from "./features/rd_lab";
import { CompaniesListPane, CompaniesPage, Company, CompanyPage, DataLibrary, companyTabOf, Definitions, Feeds, Issues, Outputs, Search, SecurityMaster, SmartSearch } from "./features/data_hub";
import { Agent, BackgroundAgents, RunHistory } from "./features/agent";

const TABS = [
  { id: "home", label: "Start" },
  { id: "stewardiq", label: "StewardIQ" },
  { id: "argus", label: "Argus View" },
  { id: "transitionIntel", label: "Design Studio" },
  { id: "rdLab", label: "Theme Lab" },
  { id: "dataHub", label: "Data Hub" },
  { id: "search", label: "Search" },
  { id: "securityMaster", label: "Security Master" },
  { id: "feeds", label: "Feeds" },
  { id: "issues", label: "Issues" },
  { id: "smartSearch", label: "Smart Search" },
  { id: "outputs", label: "Outputs" },
  { id: "theme", label: "Theme Builder" },
  { id: "taxonomy", label: "Taxonomies" },
  { id: "emergingThemes", label: "Theme Radar" },
  { id: "themes", label: "Theme dossiers" },
  { id: "designStrategy", label: "Build a thematic universe" },
  { id: "backgroundAgents", label: "Background Agents" },
  { id: "transitionBarrier", label: "Barriers" },
  { id: "portfolios", label: "Portfolios" },
  { id: "portfolio-monitoring", label: "Portfolio analytics" },
  { id: "transition", label: "Plan assessment" },
  { id: "inbox", label: "Inbox" },
  { id: "agent", label: "Agent" },
  { id: "stewardship", label: "Steward Workflow" },
  { id: "engagements", label: "Engagements" },
  { id: "valueChain", label: "Value Chain Explorer" },
  { id: "drivers", label: "Drivers" },
  { id: "library", label: "Data Library" },
  // Reached from company names elsewhere (#/companies/<ref>) and the palette; not in the sidebar.
  { id: "companies", label: "Company" },
  { id: "definitions", label: "Definitions" },
  { id: "issuer360", label: "Issuer 360" },
  { id: "proxybeacon", label: "ProxyBeacon" },
  { id: "whatif", label: "What-If Simulator" },
] as const;

type TabId = (typeof TABS)[number]["id"];

const isWorkspace = (id: string): id is WorkspaceId => WORKSPACES.some((w) => w.id === id);

// The pages the command palette can jump to besides its actions and old names (lib/commandPalette): every screen, plus the Steward stages and Portfolio analytics tabs.
const PALETTE_ITEMS: PaletteItem[] = [
  ...TABS.map((t) => ({ label: t.label, href: `#/${t.id}` })),
  ...STAGE_TABS.map((t) => ({ label: t.label, hint: "Steward Workflow", href: `#/stewardship/${t.id}` })),
  ...RISK_TABS.map((t) => ({ label: t.label, hint: "Portfolio analytics", href: `#/portfolio-monitoring/${t.id}` })),
  { label: "Refine a document", hint: "Agent", href: "#/agent/refine" },
  { label: "Benchmarks", hint: "Definitions", href: "#/definitions/benchmarks" },
];

/** The URL is the source of truth for where you are: `#/<tab>/<param>...`,
 * so refresh, Back and a pasted link all land on the same view -- e.g.
 * `#/review/extraction/<run id>`. */
function parsePath(pathname: string): { tab: TabId; params: string[] } {
  const [tab, ...params] = pathname.replace(/^\/?/, "").split("/").filter(Boolean).map(safeDecode);
  // Old links: the Theme Machine and the old Design Studio box (not today's Design Studio, which is #/transitionIntel) merged into Theme Lab (#/rdLab);
  // the Processes screen's processes now live on their workspace pages.
  if (tab === "themeMachine" || tab === "designStudio") return { tab: "rdLab", params: [] };
  if (tab === "processes") return { tab: workspaceOfProcess(params[0])?.id ?? "home", params: [] };
  return TABS.some((t) => t.id === tab) ? { tab: tab as TabId, params } : { tab: "home", params: [] };
}

function buildPath(tab: TabId, ...params: string[]) {
  return "/" + [tab, ...params].map(encodeURIComponent).join("/");
}

function App() {
  const location = useLocation();
  const routerNavigate = useNavigate();
  const initialTarget = redirectHash(`#${location.pathname}${location.search}`);
  const initialPath = initialTarget ? initialTarget.slice(1).split("?")[0] : location.pathname;
  const [route, setRoute] = useState(() => parsePath(initialPath));
  const active = route.tab;
  const queryClient = useQueryClient();
  const [pendingTaxonomyId, setPendingTaxonomyId] = useState<string | null>(null);

  const navigate = (tab: TabId, ...params: string[]) => routerNavigate(buildPath(tab, ...params));

  // The pathname last shown, so a navigation the open screen refuses can be put back.
  const shownPath = useRef(initialPath);
  useLayoutEffect(() => {
    if (redirectHash(`#${location.pathname}${location.search}`)) return; // moved by the effect below
    if (location.pathname === shownPath.current) return;
    // Any change of address remounts a guarded screen (its key is its params), so even a link to the same tab asks.
    if (!canLeave()) {
      routerNavigate(shownPath.current, { replace: true });
      setAgentAsk(null); // a refused move to the Agent screen must not leave its question queued
      return;
    }
    shownPath.current = location.pathname;
    setRoute(parsePath(location.pathname));
    window.scrollTo(0, 0);
  }, [location.pathname, location.search, routerNavigate]);

  // An old address is replaced once the router listens: a layout effect on the first render runs before the router's own, and its
  // move would not reach the app (the page would stay on the old address's state, without the query of the new one).
  useEffect(() => {
    const target = redirectHash(`#${location.pathname}${location.search}`);
    if (target) routerNavigate(target.slice(1), { replace: true });
  }, [location.pathname, location.search, routerNavigate]);

  // An announcement belongs to the screen it was made on: another screen starts with an empty live region.
  useEffect(() => {
    const el = document.getElementById("announcer");
    if (el) el.textContent = "";
  }, [active]);

  // A decision anywhere (see lib/announce) or a route change invalidates the cached counts and run list.
  const firstRoute = useRef(true);
  useEffect(() => {
    if (firstRoute.current) {
      firstRoute.current = false;
      return;
    }
    void queryClient.invalidateQueries({ queryKey: queryKeys.waiting });
    void queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
    void queryClient.invalidateQueries({ queryKey: queryKeys.reviewSummary });
    void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems, refetchType: "none" }); // stale only: the 2 MB list is read when a screen that lists it mounts, not on every route change
    void queryClient.invalidateQueries({ queryKey: queryKeys.ratings });
  }, [route, queryClient]);

  useEffect(() => {
    const onDecided = () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.waiting });
      void queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
      void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems });
      void queryClient.invalidateQueries({ queryKey: queryKeys.reviewSummary });
      void queryClient.invalidateQueries({ queryKey: queryKeys.ratings });
    };
    window.addEventListener("arp:decided", onDecided);
    return () => window.removeEventListener("arp:decided", onDecided);
  }, [queryClient]);

  // The rail's Inbox count: the rows the Inbox shows, refreshed on every navigation and after every decision.
  const inbox = useInboxCount();
  const inboxCount = inbox.failed ? 0 : inbox.count; // a count nobody received is unknown, never zero: the badge goes
  const recentRunsData = useQuery({ ...runListQuery, select: newestRuns }).data;
  const recentRuns = useMemo(() => recentRunsData ?? [], [recentRunsData]);

  const tabLabel = TABS.find((t) => t.id === active)!.label;
  // A Design Studio screen names itself by its h1 (spec design-studio-linear); the Ask tab keeps the workspace's label.
  const [screenTitle, setScreenTitle] = useState<string | null>(null);
  const title = screenTitle ?? tabLabel;
  // The tab title names the screen, for browser tabs and screen readers.
  useEffect(() => {
    document.title = `${title} · ARP`;
  }, [title]);
  // A screen reader hears the new screen's name after a move (F2-21): the title says where the person is, in the polite live region.
  const loaded = useRef(false);
  useEffect(() => {
    if (!loaded.current) { loaded.current = true; return; }
    const el = document.getElementById("announcer");
    if (!el) return;
    el.textContent = ""; // cleared first, so the same title speaks again (as lib/announce does)
    requestAnimationFrame(() => (el.textContent = title));
  }, [title]);

  const [paletteOpen, setPaletteOpen] = useState(false);
  const me = useMe();
  const canAsk = me != null && me.role !== "viewer";
  // The context panel and its Ask chat: their state and keys live here, so they survive page changes.
  const panel = useContextPanel();
  const chat = useAskChat(canAsk, `#${location.pathname}${location.search}`, tabLabel, panel.show);
  // A phone shows the list pane or the page, never both: the list while the address is the area's own, the page once a link of the list was followed.
  const list = listOf(areaOf(`#${location.pathname}`), `#${location.pathname}`);
  const [picked, setPicked] = useState(false);
  useEffect(() => setPicked(false), [location.pathname]);
  // A panel a page's pick opened ends with the route. A layout effect runs before the new page's own effects, which may open it again.
  const { closeForRoute } = panel;
  useLayoutEffect(() => closeForRoute(), [location.pathname, closeForRoute]);
  const showList = !!list && !picked && `#${location.pathname}` === list.root && !location.search; // `#/agent?mode=…` is a page, not the list
  // Ask ARP lives on the Agent screen: Ctrl/⌘J focuses its composer, the palette's ask sends a new ask thread there.
  const [agentFocus, setAgentFocus] = useState(0);
  const [agentAsk, setAgentAsk] = useState<{ id: number; question: string } | null>(null);
  // The palette's ask and a workspace's Ask ARP box send a new ask thread on the Agent screen.
  const askAgent = (question: string) => { setAgentAsk({ id: Date.now(), question }); navigate("agent"); };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen(true);
      }
      const target = ctrlJTarget(canAsk);
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j" && target) {
        e.preventDefault();
        routerNavigate(target.replace(/^#/, ""));
        setAgentFocus(Date.now());
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [canAsk, routerNavigate]);
  function go(id: TabId) {
    navigate(id);
  }

  // A hand-over opens step 1 of a new Argus flow with the companies listed; the Transition Plan one also picks that template.
  // One hand-over at a time: a double click on "Argus →" must not start two flows.
  const sendToArgus = useRef(singleFlight((to: "argus" | "transitionPlan", path: string, schema?: SchemaRef) =>
    openNewFlow({ universePath: path, schema, preset: to === "transitionPlan" ? "transition_plan" : null }))).current;

  function sendToTheme(taxonomyId: string) {
    setPendingTaxonomyId(taxonomyId);
    navigate("rdLab", "match");
  }

  const [compact, setCompact] = useState(() => {
    try { return localStorage.getItem("arp.sidebarCompact") === "1"; } catch { return false; }
  });
  // With the panel pushing the page on a window under 1400 px, the sidebar gives its width to the page.
  const tight = useNarrow("(max-width: 1399px)") && panel.docked && panel.shown;
  const compactNow = compact || tight;
  const toggleCompact = () => setCompact((c) => {
    const next = !c;
    try { localStorage.setItem("arp.sidebarCompact", next ? "1" : "0"); } catch { /* storage blocked */ }
    return next;
  });

  const [leftHidden, setLeftHidden] = useState(() => {
    try { return localStorage.getItem("arp.leftHidden") === "1"; } catch { return false; }
  });
  const toggleLeft = () => setLeftHidden((h) => {
    const next = !h;
    try { localStorage.setItem("arp.leftHidden", next ? "1" : "0"); } catch { /* storage blocked */ }
    return next;
  });

  const [navW, setNavW] = useState(() => {
    try { const n = Number(localStorage.getItem("arp.navW")); return Number.isFinite(n) && n >= 148 && n <= 280 ? n : 196; } catch { return 196; }
  });
  const [listW, setListW] = useState(() => {
    try { const n = Number(localStorage.getItem("arp.listW")); return Number.isFinite(n) && n >= 168 && n <= 360 ? n : 228; } catch { return 228; }
  });
  const updateNavW = (next: number) => {
    const clamped = Math.min(280, Math.max(148, Math.round(next)));
    setNavW(clamped);
    try { localStorage.setItem("arp.navW", String(clamped)); } catch { /* storage blocked */ }
  };
  const updateListW = (next: number) => {
    const clamped = Math.min(360, Math.max(168, Math.round(next)));
    setListW(clamped);
    try { localStorage.setItem("arp.listW", String(clamped)); } catch { /* storage blocked */ }
  };
  const proposalDWorkbench = active === "rdLab" && route.params[0] !== "new" && route.params[0] !== "match" && route.params[0] !== "research";
  const argusMeridianWorkbench = active === "argus";
  const autoHideLeft = list?.workspace === "rdLab" && panel.shown && !panel.docked;
  const listShown = !!list && !leftHidden && !autoHideLeft && !proposalDWorkbench && !argusMeridianWorkbench;
  const statusDots = useMemo(() => computeStatusDots(recentRuns, inboxCount), [recentRuns, inboxCount]);

  return (
    <AskPanelContext.Provider value={{ show: chat.show, about: chat.about, asking: chat.asking !== null }}>
    <PanelSelectionContext.Provider value={panel.setSelection}>
    <PanelShowContext.Provider value={panel.showForPage}>
    <PanelShownContext.Provider value={panel.shown}>
    <PanelHideContext.Provider value={panel.hide}>
    <ScreenTitleContext.Provider value={setScreenTitle}>
    <div
      className={`app-shell app-shell-linear${compactNow ? " app-shell-compact" : ""}${listShown ? " app-shell-list" : ""}${panel.shown && panel.docked ? " app-shell-ctx" : ""}${autoHideLeft ? " app-shell-tl-ctx" : ""}`}
      data-phone={showList && !proposalDWorkbench && !argusMeridianWorkbench ? "list" : "page"}
      style={{ "--ctx-w": `${panel.width}px`, "--nav-w": compactNow ? "56px" : `${navW}px`, "--list-w": `${listW}px` } as CSSProperties}
    >
      {/* Routing lives in the hash, so the skip link focuses <main> instead of
          following an in-page anchor. */}
      <a
        className="skip-link"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        Skip to content
      </a>
      <div id="announcer" className="visually-hidden" role="status" aria-live="polite" />
      <div className="wb-rail-wrap">
        <Rail
          hash={`#${location.pathname}`}
          search={location.search}
          inbox={inboxCount || null}
          onSearch={() => setPaletteOpen(true)}
          onAsk={chat.show}
          askShown={panel.shown && panel.chosen === "ask"}
          panelShown={panel.shown}
          onPanel={() => (panel.shown ? panel.hide() : panel.show())}
          leftShown={listShown || (argusMeridianWorkbench && !leftHidden)}
          onToggleLeft={list ? toggleLeft : undefined}
          compact={compactNow}
          onToggleCompact={toggleCompact}
        />
        {!compactNow && <PaneGrip label="Resize navigation rail" value={navW} min={148} max={280} onChange={updateNavW} />}
      </div>
      {listShown && (
        <div className="wb-list-wrap">
          {!list.workspace && (list.root === "#/companies"
            ? <CompaniesListPane hash={`#${location.pathname}`} onPick={() => setPicked(true)} />
            : list.name
              ? <SlotListPane name={list.name} onPick={() => setPicked(true)} />
              : <PortfolioListPane hash={`#${location.pathname}`} search={location.search} onPick={() => setPicked(true)} />)}
          {list.workspace === "rdLab" && <ThemeLabList hash={`#${location.pathname}`} onPick={() => setPicked(true)} />}
          {list.workspace === "stewardiq" && <StewardIQList hash={`#${location.pathname}`} search={location.search} onPick={() => setPicked(true)} statusDots={statusDots} />}
          {list.workspace && list.workspace !== "rdLab" && list.workspace !== "stewardiq" && list.kind === "runs" && <RunsList selected={new URLSearchParams(location.search).get("run")} onPick={() => setPicked(true)} statusDots={statusDots} />}
          {list.workspace && list.workspace !== "rdLab" && list.workspace !== "stewardiq" && list.kind === "flow" && <FlowStepList hash={`#${location.pathname}`} onPick={() => setPicked(true)} statusDots={statusDots} />}
          {list.workspace && list.workspace !== "rdLab" && list.workspace !== "stewardiq" && list.kind === "links" && <ListPane workspace={list.workspace} hash={`#${location.pathname}`} onPick={() => setPicked(true)} statusDots={statusDots} />}
          <PaneGrip label="Resize workspace pane" value={listW} min={168} max={360} onChange={updateListW} />
        </div>
      )}
      {paletteOpen && (
        <CommandPalette
          items={paletteItems(PALETTE_ITEMS, recentRuns.map(runItem))}
          onClose={() => setPaletteOpen(false)}
          onAsk={canAsk ? chat.askNow : undefined}
          keys={[...(active === "inbox" ? INBOX_KEYS : active === "argus" && route.params[0] === "review" ? REVIEW_KEYS : []), ASK_KEY]}
        />
      )}
      <main className="app-main" id="main" tabIndex={-1}>
        {list && !argusMeridianWorkbench && <a className="wb-back" href={list.root} onClick={() => setPicked(false)}>Back</a>}
        <ProcessBar tab={active} sub={route.params[0]} />
        <ErrorBoundary resetKey={route} onReset={() => dropRadar(queryClient)}>
        <Suspense fallback={<p className="muted" role="status">Loading…</p>}>
        {active === "home" && <HomePage />}
        {active === "inbox" && <Inbox search={location.search} />}
        {active === "argus" && (
          <ArgusMeridianShell
            hash={`#${location.pathname}`}
            search={location.search}
            inboxCount={inboxCount}
            leftHidden={leftHidden}
            contextPanelShown={panel.shown}
            onSearch={() => setPaletteOpen(true)}
            onPick={() => setPicked(true)}
          >
            {route.params[0] === "new" && <ArgusNew preset={route.params[1] ?? null} />}
            {route.params[0] === "glasbox" && <ArgusGlasbox runId={route.params[1] ?? null} />}
            {route.params[0] === "docs" && <DataLibrary initialTab="parsed" />}
            {route.params[0] === "desk" && (route.params[1] ? <DeskChat key={route.params[1]} chatId={route.params[1]} /> : <DeskStart />)}
            {route.params[0] === "ledger" && <ArgusLedger companyId={route.params[1] ?? null} />}
            {route.params[0] === "settings" && <ArgusSettings />}
            {route.params[0] === "ratings" && <RatingsRoute params={route.params.slice(1)} />}
            {route.params[0] === "run" && route.params[1] && <ArgusRunPage key={route.params[1]} runId={route.params[1]} />}
            {route.params[0] === "runs" && <RunHistory search={location.search} />}
            {route.params[0] === "inspector" && <ArgusInspector key={route.params[1] ?? "inspector"} runId={route.params[1] ?? null} companyId={route.params[2] ?? null} fieldId={route.params[3] ?? null} />}
            {route.params[0] === "run-review" && route.params[1] && <ArgusRunSuggestions key={route.params[1]} runId={route.params[1]} />}
            {route.params[0] === "review" && <ArgusReview key={route.params[1] ?? "all"} runId={route.params[1] ?? null} itemKey={route.params[2] ?? null} />}
            {!ARGUS_SCREENS.has(route.params[0]) && (route.params[0] ? <ArgusFlow key={route.params[0]} flowId={route.params[0]} param={route.params[1]} itemKey={route.params[2]} view={route.params[3]} /> : <ArgusView search={location.search} />)}
          </ArgusMeridianShell>
        )}
        {active === "rdLab" && route.params[0] !== "new" && route.params[0] !== "match" && route.params[0] !== "research" && <ThemeLab canAsk={canAsk} />}
        {active === "rdLab" && route.params[0] === "new" && <ThemeNew />}
        {active === "rdLab" && route.params[0] === "research" && <ThemeLabResearch />}
        {active === "rdLab" && route.params[0] === "match" && !route.params[1] && <ThemeBuilder key="start" initialRunId={null} onSendToArgus={(path, schema) => sendToArgus("argus", path, schema)} pendingTaxonomyId={pendingTaxonomyId} onPendingTaxonomyTaken={() => setPendingTaxonomyId(null)} />}
        {active === "rdLab" && route.params[0] === "match" && route.params[1] && !route.params[2] && <MatchRun key={route.params[1]} runId={route.params[1]} />}
        {active === "rdLab" && route.params[0] === "match" && route.params[1] && route.params[2] === "review" && <MatchReview key={route.params[1]} runId={route.params[1]} />}
        {active === "rdLab" && route.params[0] === "match" && route.params[1] && route.params[2] === "results" && <ThemeBuilder key={route.params[1]} initialRunId={route.params[1]} onSendToArgus={(path, schema) => sendToArgus("argus", path, schema)} pendingTaxonomyId={null} onPendingTaxonomyTaken={() => undefined} />}
        {(active === "transitionIntel" || active === "dataHub") && <WorkbenchOverview key={active} id={active} />}
        {active === "stewardiq" && <StewardCockpit />}
        {isWorkspace(active) && active !== "argus" && active !== "stewardiq" && active !== "rdLab" && active !== "transitionIntel" && active !== "dataHub" && <WorkspacePage key={active} id={active} canAsk={canAsk} />}
        {active === "definitions" && (!route.params[0] || route.params[0] === "extraction" || route.params[0] === "benchmarks") && <Definitions schemaId={route.params[1]} search={location.search} benchmarks={route.params[0] === "benchmarks" ? route.params.slice(1) : undefined} />}
        {active === "search" && <Search />}
        {active === "securityMaster" && <SecurityMaster />}
        {active === "feeds" && <Feeds />}
        {active === "issues" && <Issues />}
        {active === "smartSearch" && <SmartSearch />}
        {active === "outputs" && <Outputs />}
        {active === "taxonomy" && route.params[0] === "authority" && <AuthorityTaxonomyRun key={route.params[1] ?? "new"} runId={route.params[1]} />}
        {active === "taxonomy" && route.params[0] === "graph" && Number.isInteger(Number(route.params[2])) && <ThemeGraph key={`${route.params[1]}/${route.params[2]}`} taxonomyId={route.params[1]} version={Number(route.params[2])} nodeId={route.params[3]} />}
        {active === "taxonomy" && route.params[0] === "theme" && route.params[1] && <TaxonomyStepper key={route.params[1]} taxonomyId={route.params[1]} step={route.params[2]} onUseInTheme={sendToTheme} />}
        {active === "taxonomy" && !["authority", "graph"].includes(route.params[0]) && !(route.params[0] === "theme" && route.params[1]) && <TaxonomyLibrary catalog={route.params[0] === "catalog"} creating={route.params[0] === "new"} tab={route.params[0]} />}
        {active === "emergingThemes" && <EmergingThemesDetector onNavigate={(tab) => (tab === "theme" ? navigate("rdLab", "match") : go(tab))} radarId={route.params[0] ?? null} />}
        {active === "designStrategy" && <DesignStrategy />}
        {active === "themes" && <ThemeDossiers params={route.params} onFindCompanies={sendToTheme} onAsk={canAsk ? askAgent : undefined} />}
        {active === "backgroundAgents" && <BackgroundAgents />}
        {active === "transition" && <TransitionWorkbench params={route.params} />}
        {active === "transitionBarrier" && <TransitionBarrierAssessment params={route.params} />}
        {active === "portfolios" && (route.params[0] ? <PortfolioPage key={route.params[0]} portfolioId={route.params[0]} tab={route.params[1]} /> : <Portfolios group={new URLSearchParams(location.search).get("group")} />)}
        {active === "portfolio-monitoring" && <PortfolioRiskMonitoringTool key={route.params[0]} initialSub={route.params[0]} onSendUniverse={(to, path) => sendToArgus(to, path)} />}
        {active === "agent" && (
          <Agent selected={agentSelection(route.params)} canAsk={canAsk} focusToken={agentFocus} pendingAsk={agentAsk}
            onPendingAskTaken={() => setAgentAsk(null)} search={location.search} onSearch={(q) => routerNavigate(`/agent${q}`)}
            onSelect={(s) => (s ? navigate("agent", ...agentParams(s)) : navigate("agent"))} />
        )}
        {active === "stewardship" && <StewardWorkflow initialTab={route.params[0]} />}
        {active === "engagements" && <Engagements sub={route.params[0]} />}
        {active === "valueChain" && <ValueChainExplorer key={route.params.join("/")} params={route.params} />}
        {active === "drivers" && (route.params[0] ? <DriverPage key={route.params[0]} driverId={route.params[0]} /> : <Drivers />)}
        {active === "library" && <DataLibrary />}
        {active === "companies" && (!route.params[0] ? <CompaniesPage /> : route.params[1] === "facts" ? <Company companyRef={route.params[0]} /> : <CompanyPage key={route.params[0]} companyRef={route.params[0]} tab={companyTabOf(route.params[1])} />)}
        {active === "issuer360" && <Issuer360 params={route.params} />}
        {active === "proxybeacon" && <ProxyBeacon sub={route.params[0]} search={location.search} />}
        {active === "whatif" && <WhatIf />}
        </Suspense>
        </ErrorBoundary>
      </main>
      {panel.shown && <ContextPanel panel={panel} chat={chat} title={title} ask={areaOf(`#${location.pathname}`) !== "argus"} />}
    </div>
    </ScreenTitleContext.Provider>
    </PanelHideContext.Provider>
    </PanelShownContext.Provider>
    </PanelShowContext.Provider>
    </PanelSelectionContext.Provider>
    </AskPanelContext.Provider>
  );
}

/** Vertical 1px hairline drag grip on the right edge of the Nav Rail or Left Panel. */
function PaneGrip({ label, value, min, max, onChange }: { label: string; value: number; min: number; max: number; onChange: (next: number) => void }) {
  const start = useRef<{ x: number; w: number } | null>(null);
  return (
    <div
      className="wb-pane-grip"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      tabIndex={0}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      onPointerDown={(e) => {
        e.preventDefault();
        e.currentTarget.setPointerCapture?.(e.pointerId);
        start.current = { x: e.clientX, w: value };
      }}
      onPointerMove={(e) => {
        if (start.current) onChange(start.current.w + (e.clientX - start.current.x));
      }}
      onPointerUp={() => { start.current = null; }}
      onPointerCancel={() => { start.current = null; }}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") { e.preventDefault(); onChange(value + 16); }
        else if (e.key === "ArrowLeft") { e.preventDefault(); onChange(value - 16); }
      }}
    />
  );
}

/** The palette's recent runs: the 50 touched last. */
const newestRuns = (runs: RunManifest[]) => [...runs].sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)).slice(0, 50);

/** Opening ARP lands on the landing page; any other address opens the app as before. */
export function AppEntry() {
  const { pathname } = useLocation();
  useRunBeat();
  return entryTab(`#${pathname}`) === "welcome" ? <Landing /> : <App />;
}

function Root() {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <HashRouter>
        <AppEntry />
      </HashRouter>
    </QueryClientProvider>
  );
}

export default Root;
