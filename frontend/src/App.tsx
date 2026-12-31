import { Suspense, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, useTransition, type CSSProperties } from "react";
import { QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { HashRouter, Route, Routes, UNSAFE_NavigationContext as NavigationContext, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { canLeave } from "./lib/leaveGuard";
import { HomePage } from "./pages/Home";
import { Inbox } from "./pages/Inbox";
import { singleFlight } from "./lib/argusFlow";
import { projectKeys } from "./lib/argusProjects";
import { workspaceOfProcess } from "./lib/processes";
import { CommandPalette } from "./components/CommandPalette";
import { KeyShortcuts } from "./components/KeyShortcuts";
import { paletteItems, runItem, taskItem, type PaletteItem } from "./lib/commandPalette";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { dropRadar } from "./lib/useRadar";
import { agentParams, agentSelection, ctrlJTarget } from "./lib/agent";
import { useMe } from "./lib/reviewer";
import { ListPane } from "./components/workbench/ListPane";
import { StewardIQList } from "./components/workbench/StewardIQList";
import { LastThemeNav } from "./pages/theme-builder/ThemeLabNav";
import { PortfolioListPane } from "./components/workbench/PortfolioListPane";
import { ArgusMeridianShell } from "./components/argus_workbench/ArgusMeridianShell";
import { Tooltips } from "./components/ui/Tooltips";
import { WorkbenchShell } from "./components/workbench/WorkbenchShell";
import { Rail } from "./components/workbench/Rail";
import { ASK_KEY, INBOX_KEYS, REVIEW_KEYS } from "./lib/keys";
import { areaOf, listOf } from "./lib/workbench";
import { AgentList } from "./features/agent/AgentList";
import { inboxQuery } from "./lib/inbox";
import { useInboxCount, useOpenValues, useWorkspaceStates } from "./lib/useInbox";
import { ContextPanel } from "./components/ContextPanel";
import { ScreenTitleContext } from "./lib/screenTitle";
import { useNarrow } from "./lib/useNarrow";
import { PanelHideContext, PanelSelectionContext, PanelShownContext, PanelShowContext, useContextPanel } from "./lib/contextPanel";
import { AskPanelContext, useAskChat } from "./lib/useAskChat";
import { ARGUS_SCREENS } from "./lib/sidebar";
import type { RunManifest, SchemaRef } from "./types";
import { useRunBeat } from "./lib/runList";
import { useRuns } from "./lib/hubData";
import { useRunWatch } from "./lib/useRunWatch";
import { RunIsland } from "./components/workbench/RunIsland";
import { runListQuery } from "./lib/sharedQueries";
import { createQueryClient, queryKeys } from "./lib/queryClient";
import { entryTab, redirectHash, safeDecode } from "./lib/nav";
import { WORKBENCH } from "./lib/schemaAddress";
import { Landing } from "./pages/Landing";
import { NotFound } from "./pages/NotFound";
import { tabTitle, useScreenHeading } from "./lib/tabTitle";
import { ArgusFlow, ArgusGlasbox, ArgusInspector, ArgusProject, ArgusReview, ArgusRunPage, ArgusRunSuggestions, ArgusNew, ArgusView, ResearchDesk, openNewFlow } from "./features/argus";
import {
  Engagements,
  ProxyBeacon,
  WhatIf,
  EngagementCompanies,
  EngagementVoice,
  EngagementCaseStudies,
  DeskLedger,
  DeskReports,
  EngagementFigures,
  DeskStandards,
  DeskSettings,
  DeskToday,
  DeskTracker,
  DeskLogContact,
  StewardReviewQueue,
} from "./features/stewardiq";
import { TransitionBarrierAssessment, TransitionWorkbench } from "./features/transition";
import {
  EmergingThemesDetector,
  Drivers,
  DriverPage,
  CompanyRisks,
  Research,
  ThemeLab,
} from "./features/rd_lab";
import { AnalyticsPage, CompaniesListPane, CompaniesPage, Company, CompanyPage, ContactPage, DataHubOverview, DataHubPane, DataLibrary, companyTabOf, Feeds, SecurityMaster, ChecksPage, AlertsPage, PORTFOLIO_VIEWS, PortfolioListPage, ReleasePage } from "./features/data_hub";
import { Agent, RunHistory } from "./features/agent";

const TABS = [
  { id: "home", label: "Start" },
  { id: "stewardiq", label: "StewardIQ" },
  { id: "argus", label: "Argus View" },
  { id: "rdLab", label: "Theme Lab" },
  { id: "dataHub", label: "Data Hub" },
  { id: "securityMaster", label: "Security Master" },
  { id: "checks", label: "Data Checks" },
  { id: "feeds", label: "Feeds" },
  { id: "release", label: "Release" },
  { id: "emergingThemes", label: "Theme Radar" },
  { id: "backgroundAgents", label: "Background agents" },
  { id: "transitionBarrier", label: "Transition Barriers" },
  { id: "portfolios", label: "Portfolios" },
  { id: "transition", label: "Plan Assessments" },
  { id: "inbox", label: "Inbox" },
  { id: "agent", label: "Agent ARP" },
  { id: "reports", label: "Standard reports" },
  { id: "stewardship", label: "Steward Workflow" },
  { id: "engagements", label: "Engagements" },
  { id: "drivers", label: "Drivers" },
  { id: "research", label: "Research" },
  { id: "risks", label: "Company risks" },
  { id: "library", label: "Data Library" },
  // Reached from company names elsewhere (#/companies/<ref>) and the palette; not in the sidebar.
  { id: "companies", label: "Company" },
  { id: "proxybeacon", label: "Proxy Desk" },
  { id: "whatif", label: "What-If Simulator" },
] as const;

type TabId = (typeof TABS)[number]["id"];

// The pages the command palette can jump to besides its actions and old names (lib/commandPalette): every screen, plus the Review Queue and the views of Portfolios.
const PALETTE_ITEMS: PaletteItem[] = [
  ...TABS.map((t) => ({ label: t.label, href: `#/${t.id}` })),
  { label: "Review Queue", hint: "StewardIQ", href: "#/stewardship/review" },
  ...PORTFOLIO_VIEWS.map((v) => ({ label: v.label, hint: "Portfolios", href: `#/portfolios/all/${v.id}` })),
  { label: "Alerts & Rules", hint: "Portfolios", href: "#/portfolios/alerts" },
  { label: "Load holdings", hint: "Data Hub", href: "#/feeds/load/holdings" },
  { label: "Schema Workbench", hint: "Design Studio", href: `#${WORKBENCH}` },
  { label: "Benchmarks", hint: "Design Studio", href: "#/transition/benchmarks" },
];

/** The URL is the source of truth for where you are: `#/<tab>/<param>...`,
 * so refresh, Back and a pasted link all land on the same view -- e.g.
 * `#/review/extraction/<run id>`. */
function parsePath(pathname: string): { tab: TabId | "notFound"; params: string[] } {
  const [tab, ...params] = pathname.replace(/^\/?/, "").split("/").filter(Boolean).map(safeDecode);
  // Old links: the Theme Machine and the old Design Studio box (not today's Design Studio, which is #/transition/workbench) merged into Theme Lab (#/rdLab);
  // the Processes screen's processes now live on their workspace pages.
  if (tab === "themeMachine" || tab === "designStudio") return { tab: "rdLab", params: [] };
  if (tab === "processes") {
    const id = workspaceOfProcess(params[0])?.id ?? "home";
    return id === "transitionIntel" ? { tab: "transition", params: ["workbench"] } : { tab: id, params: [] };
  }
  if (!tab) return { tab: "home", params: [] };
  return TABS.some((t) => t.id === tab) ? { tab: tab as TabId, params } : { tab: "notFound", params: [] }; // an old address is moved before it gets here (lib/nav)
}

function buildPath(tab: TabId, ...params: string[]) {
  return "/" + [tab, ...params].map(encodeURIComponent).join("/");
}

const noPanel = () => undefined;

/** How long a click may leave the open screen as it is while the code of the next one loads. */
const SHOW_LOADING_AFTER_MS = 150;

/** The place of the open page in the browser's history, for any entry: the Navigation API knows it, where a link of the app (`href="#/..."`) makes
 * entries the router has not numbered. Without the API (an older browser) it is not known. */
const historyIndex = (): number | undefined => (window as { navigation?: { currentEntry?: { index: number } } }).navigation?.currentEntry?.index;

function App() {
  const location = useLocation();
  const routerNavigate = useNavigate();
  const navigationType = useNavigationType();
  const shownIndex = useRef(historyIndex()); // where the shown page stands in the history, so a refused Back can step forward again
  const initialTarget = redirectHash(`#${location.pathname}${location.search}`);
  const [initialPath, initialQuery] = initialTarget ? initialTarget.slice(1).split("?") : [location.pathname, location.search.slice(1)];
  const [route, setRoute] = useState(() => parsePath(initialPath));
  const active = route.tab;
  const queryClient = useQueryClient();

  const navigate = (tab: TabId, ...params: string[]) => routerNavigate(buildPath(tab, ...params));

  // The address last shown, so a navigation the open screen refuses can be put back. ProxyDesk has its views in the
  // query and keeps unsaved work: like everything drawn below it gets `shown`, not the router's address, and stays mounted until the person has agreed to leave.
  const [shown, setShown] = useState({ pathname: initialPath, search: initialQuery ? `?${initialQuery}` : "" });
  const [moving, startMove] = useTransition();
  const agreed = useRef(shown); // `shown`, or what it becomes once the code of the next screen is there
  useLayoutEffect(() => {
    if (redirectHash(`#${location.pathname}${location.search}`)) return; // moved by the effect below
    const index = historyIndex();
    if (location.pathname === agreed.current.pathname && location.search === agreed.current.search) {
      shownIndex.current = index;
      return;
    }
    // Any change of path remounts a guarded screen (its key is its params), so even a link to the same tab asks. The Schema Workbench
    // asks by itself before a move inside its query; a form that the new query would reset says so when it registers.
    const queryOnly = location.pathname === agreed.current.pathname && active !== "proxybeacon";
    if (!canLeave(queryOnly)) {
      // A refused Back or Forward steps back to the shown page: replacing its entry would lose the page it led to. An address that
      // replaced the shown entry (`location.replace`) stays on its place, and stepping by 0 would reload the page.
      if (navigationType === "POP" && index !== undefined && shownIndex.current !== undefined && index !== shownIndex.current) routerNavigate(shownIndex.current - index);
      else routerNavigate(agreed.current.pathname + agreed.current.search, { replace: true });
      return;
    }
    shownIndex.current = index;
    const moved = location.pathname !== agreed.current.pathname;
    const next = { pathname: location.pathname, search: location.search };
    agreed.current = next;
    // As a transition the open screen stays until the code of the next one is there. Otherwise React shows "Loading…" and
    // keeps it for at least 300 ms, also when the code came after 40 ms.
    startMove(() => {
      setShown(next);
      if (moved) setRoute(parsePath(location.pathname));
    });
  }, [location.pathname, location.search, navigationType, active, routerNavigate, startMove]);
  // Until then the open screen must not call the person back: a search box that writes its text into the address a moment later would.
  const router = useContext(NavigationContext);
  const pagesRouter = useMemo(() => {
    const unlessLeft = (go: typeof router.navigator.push): typeof go => (to, state, options) => {
      const back = typeof to !== "string" && to.pathname === shown.pathname && agreed.current.pathname !== shown.pathname;
      if (!back) go(to, state, options);
    };
    const { push, replace } = router.navigator;
    return { ...router, navigator: { ...router.navigator, push: unlessLeft(push), replace: unlessLeft(replace) } };
  }, [router, shown.pathname]);
  // On a slow line the same move is made without the transition, which shows "Loading…" in the new screen's place.
  useEffect(() => {
    if (!moving) return;
    const timer = setTimeout(() => {
      setShown(agreed.current);
      if (agreed.current.pathname !== shown.pathname) setRoute(parsePath(agreed.current.pathname));
    }, SHOW_LOADING_AFTER_MS);
    return () => clearTimeout(timer);
  }, [moving, shown.pathname]);
  const scrolledFor = useRef(route);
  useLayoutEffect(() => {
    if (scrolledFor.current === route) return;
    scrolledFor.current = route;
    window.scrollTo(0, 0);
  }, [route]);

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
    void queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
    void queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
    void queryClient.invalidateQueries({ queryKey: queryKeys.reviewSummary }, { cancelRefetch: false }); // a page that just mounted is already reading it (a moved address makes two route changes): one read, not a cancelled one and a second
    void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems, refetchType: "none" }); // stale only: the 2 MB list is read when a screen that lists it mounts, not on every route change
  }, [route, queryClient]);

  useEffect(() => {
    const onDecided = () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.waiting });
      void queryClient.invalidateQueries({ queryKey: queryKeys.inbox });
      void queryClient.invalidateQueries({ queryKey: queryKeys.allRuns });
      void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems });
      void queryClient.invalidateQueries({ queryKey: queryKeys.reviewSummary });
      void queryClient.invalidateQueries({ queryKey: projectKeys.all });
    };
    window.addEventListener("arp:decided", onDecided);
    return () => window.removeEventListener("arp:decided", onDecided);
  }, [queryClient]);

  // The rail's Inbox count: the tasks for you, refreshed on every navigation, after every decision and every 30 s.
  const inbox = useInboxCount();
  const stateOf = useWorkspaceStates();
  const watch = useRunWatch(useRuns().runs, `#${location.pathname}${location.search}`);
  const inboxCount = inbox.failed ? "?" : inbox.count || null; // a count nobody received is unknown, never zero: the badge goes and a neutral mark stands there
  const inboxTasks = useQuery(inboxQuery).data?.you;
  const openValues = useOpenValues(active === "argus");
  const recentRunsData = useQuery({ ...runListQuery, select: newestRuns }).data;
  const recentRuns = useMemo(() => recentRunsData ?? [], [recentRunsData]);

  const tabLabel = active === "notFound" ? "Page not found" : TABS.find((t) => t.id === active)!.label;
  // A Design Studio screen names itself by its h1 (spec design-studio-linear); the Ask tab keeps the workspace's label.
  const [screenTitle, setScreenTitle] = useState<string | null>(null);
  const title = screenTitle ?? tabLabel;
  // The browser tab names the page and its workspace; the announcement for a screen reader says the page alone (spec nine-medium-ux-findings).
  const heading = useScreenHeading(`${shown.pathname}${shown.search}`);
  const areaList = listOf(areaOf(active === "notFound" ? "#/" : `#${buildPath(active, ...route.params)}`)); // the page's own address, so an old one (`#/themeMachine`) names its workspace too
  const workspaceName = areaList?.workspace ? areaList.name : null;
  const ofCompany = (active === "companies" && !!route.params[0]) || (active === "transition" && route.params[0] === "company");
  const page = active === "home" ? "Home" : active === "notFound" ? "Page not found" : ofCompany ? screenTitle ?? heading : heading ?? screenTitle;
  useEffect(() => {
    document.title = tabTitle({ page, workspace: workspaceName, company: ofCompany, fallback: tabLabel });
  }, [page, workspaceName, ofCompany, tabLabel]);
  // A screen reader hears the new screen's name after a move (F2-21): the title says where the person is, in the polite live region.
  const loaded = useRef(false);
  useEffect(() => {
    if (!loaded.current) { loaded.current = true; return; }
    const el = document.getElementById("announcer");
    if (!el) return;
    el.textContent = ""; // cleared first, so the same title speaks again (as lib/announce does)
    requestAnimationFrame(() => (el.textContent = page ?? title));
  }, [page, title]);

  const [paletteOpen, setPaletteOpen] = useState(false);
  const me = useMe();
  const canAsk = me != null && me.role !== "viewer";
  // The context panel and its Ask chat: their state and keys live here, so they survive page changes.
  const [askInPanel, setAskInPanel] = useState(false); // the person opened the panel with its switch, so it offers the chat on every page
  const panel = useContextPanel(areaOf(`#${shown.pathname}`) ?? "app");
  // The Agent page is the chat itself, so an ask there puts the cursor in its chat box instead of opening the Ask tab beside it.
  const onAgent = active === "agent" || active === "reports" || active === "backgroundAgents"; // Standard reports (`#/reports?report=…`) and Background agents are pages of it with an address of their own
  const chat = useAskChat(canAsk, `#${shown.pathname}${shown.search}`, tabLabel, onAgent ? noPanel : panel.show);
  // A phone shows the list pane or the page, never both: the list while the address is the area's own, the page once a link of the list was followed.
  const list = listOf(areaOf(`#${shown.pathname}`));
  const [picked, setPicked] = useState(false);
  // On a phone the rail's "Workspace pane" button brings the left pane back over the page.
  const phone = useNarrow("(max-width: 759px)");
  const [phoneList, setPhoneList] = useState(false);
  useEffect(() => setPicked(false), [shown.pathname]);
  useEffect(() => setPhoneList(false), [shown.pathname, shown.search]);
  // A panel a page's pick opened ends with the route. A layout effect runs before the new page's own effects, which may open it again.
  // The Agent page has its steps and sources open while the panel is a column; one the person closed there stays closed until they come back.
  const { closeForRoute, openForRoute } = panel;
  const hadPanel = useRef(false);
  useLayoutEffect(() => {
    const withPanel = /^\/(agent|reports|library\/(document|value))(\/|$)/.test(shown.pathname);
    closeForRoute(withPanel && hadPanel.current);
    if (withPanel && !hadPanel.current) openForRoute();
    hadPanel.current = withPanel;
  }, [shown.pathname, closeForRoute, openForRoute]);
  // Over the page of the Inbox (a phone), the panel closes once the task it showed is gone: an empty one would only cover the list.
  const hadSelection = useRef(false);
  useEffect(() => {
    if (active === "inbox" && hadSelection.current && !panel.selection) closeForRoute(true);
    hadSelection.current = panel.selection !== null;
  }, [active, panel.selection, closeForRoute]);
  const showList = !!list && !picked && !onAgent && `#${shown.pathname}` === list.root && !shown.search; // `#/agent?mode=…` is a page, not the list
  const listOnPhone = showList || phoneList;
  // Ask ARP lives on the Agent screen: Ctrl/⌘J focuses its composer, the palette's ask sends a new ask thread there.
  const [agentFocus, setAgentFocus] = useState(0);
  const [agentAsk, setAgentAsk] = useState<{ id: number; question: string } | null>(null);
  // The palette's ask on the Agent screen sends a new ask thread there.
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
  // A hand-over opens step 1 of a new Argus flow with the companies listed; the Transition Plan one also picks that template.
  // One hand-over at a time: a double click on "Argus →" must not start two flows.
  const sendToArgus = useRef(singleFlight((to: "argus" | "transitionPlan", path: string, schema?: SchemaRef) =>
    openNewFlow({ universePath: path, schema, preset: to === "transitionPlan" ? "transition_plan" : null }))).current;

  const [leftHidden, setLeftHidden] = useState(() => {
    try { return localStorage.getItem("arp.leftHidden") === "1"; } catch { return false; }
  });
  const toggleLeft = () => setLeftHidden((h) => {
    const next = !h;
    try { localStorage.setItem("arp.leftHidden", next ? "1" : "0"); } catch { /* storage blocked */ }
    return next;
  });

  // Argus and Theme Lab's own page keep their left pane's state: they render it into the shell's left column (`LeftPane`).
  const pageOwnsLeftPane = active === "argus" || active === "rdLab";
  const autoHideLeft = list?.workspace === "rdLab" && panel.shown && !panel.docked;
  const listShown = !!list && (phone || (!leftHidden && !autoHideLeft)); // a phone always has the pane to show: the hide switch is for wide screens

  // The workspace's own list pane, for every screen that is not a page of Argus or Theme Lab with its own left pane state.
  const leftPaneNode = !list ? null : (
    <>
      {!list.workspace && (list.root === "#/companies"
        ? <CompaniesListPane hash={`#${shown.pathname}`} onPick={() => setPicked(true)} />
        : list.name
          ? <AgentList hash={`#${shown.pathname}`} search={shown.search} chat={chat} onSearch={() => setPaletteOpen(true)} onPick={() => { setPicked(true); setPhoneList(false); }} />
          : <PortfolioListPane hash={`#${shown.pathname}`} onPick={() => setPicked(true)} />)}
      {list.workspace === "rdLab" && <LastThemeNav onRadar={active === "emergingThemes"} onPick={() => setPicked(true)} />}
      {list.workspace === "dataHub" && <DataHubPane hash={`#${shown.pathname}`} onPick={() => setPicked(true)} />}
      {list.workspace === "stewardiq" && <StewardIQList hash={`#${shown.pathname}`} search={shown.search} onPick={() => setPicked(true)} />}
      {list.workspace && list.workspace !== "rdLab" && list.workspace !== "stewardiq" && list.workspace !== "dataHub" && <ListPane stateOf={stateOf} workspace={list.workspace} hash={`#${shown.pathname}`} onPick={() => setPicked(true)} />}
    </>
  );

  const pageKeys = active === "inbox" ? INBOX_KEYS : active === "argus" && route.params[0] === "review" ? REVIEW_KEYS : [];
  const arrived = location.pathname === shown.pathname && location.search === shown.search; // the router's own location also has the state of the move
  return ( // `Routes` hands `shown` to every page below that asks the router for its address
    <NavigationContext.Provider value={pagesRouter}><Routes location={arrived ? location : shown}><Route path="*" element={
    <AskPanelContext.Provider value={{ show: chat.show, about: chat.about, asking: chat.asking !== null }}>
    <PanelSelectionContext.Provider value={panel.setSelection}>
    <PanelShowContext.Provider value={panel.showForPage}>
    <PanelShownContext.Provider value={panel.shown}>
    <PanelHideContext.Provider value={panel.hide}>
    <ScreenTitleContext.Provider value={setScreenTitle}>
    <div
      className={`app-shell app-shell-linear${listShown ? " app-shell-list" : ""}${panel.shown && panel.docked ? " app-shell-ctx" : ""}${autoHideLeft ? " app-shell-tl-ctx" : ""}`}
      data-phone={listOnPhone ? "list" : "page"}
      style={{ "--ctx-w": `${panel.width}px` } as CSSProperties}
    >
      {/* Routing lives in the hash, so the skip link focuses <main> (on a phone, the list that takes its place) instead of
          following an in-page anchor. */}
      <a
        className="skip-link"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          (document.querySelector<HTMLElement>(".wb-list-wrap[role=main]") ?? document.getElementById("main"))?.focus();
        }}
      >
        Skip to content
      </a>
      <div id="announcer" className="visually-hidden" role="status" aria-live="polite" />
      <div className="wb-rail-wrap">
        <Rail
          hash={`#${location.pathname}`}
          inbox={inboxCount}
          stateOf={stateOf}
          panelShown={panel.shown}
          onPanel={() => { setAskInPanel(true); if (panel.shown) panel.hide(); else panel.show(); }}
          leftShown={phone ? listOnPhone : listShown}
          onToggleLeft={list ? (phone ? () => setPhoneList((v) => !v) : toggleLeft) : undefined}
          phone={phone}
        />
      </div>
      <RunIsland running={watch.running} ended={watch.ended} news={watch.news} onSeen={watch.onSeen} high={onAgent || (active === "argus" && route.params[0] === "desk")} covered={panel.shown && !panel.docked} />
      <KeyShortcuts pageKeys={pageKeys} />
      {paletteOpen && (
        <CommandPalette
          items={paletteItems(PALETTE_ITEMS, recentRuns.map(runItem), (inboxTasks ?? []).map(taskItem))}
          onClose={() => setPaletteOpen(false)}
          onAsk={canAsk ? (onAgent ? askAgent : chat.askNow) : undefined}
          keys={[...pageKeys, ASK_KEY]}
        />
      )}
      <WorkbenchShell
        leftPane={listShown ? (pageOwnsLeftPane ? "page" : leftPaneNode) : null}
        onPick={() => setPicked(true)}
        listTitle={phone && listOnPhone && list ? list.name ?? (list.root === "#/companies" ? "Companies" : "Portfolios") : null}
        rightPane={panel.shown && <ContextPanel panel={panel} chat={chat} title={title} ask={!onAgent && (askInPanel || (active !== "inbox" && areaOf(`#${shown.pathname}`) !== "argus"))} />}
      >
        {list && !onAgent && <a className="wb-back" href={list.root} onClick={() => setPicked(false)}>Back</a>}
        <ErrorBoundary resetKey={route} onReset={() => dropRadar(queryClient)}>
        <Suspense fallback={<p className="muted loading" role="status">Loading…</p>}>
        {active === "home" && <HomePage />}
        {active === "notFound" && <NotFound />}
        {active === "inbox" && <Inbox search={shown.search} />}
        {active === "argus" && (
          <ArgusMeridianShell
            hash={`#${shown.pathname}`}
            search={shown.search}
            inboxCount={openValues}
            onPick={() => setPicked(true)}
          >
            {route.params[0] === "new" && <ArgusNew preset={route.params[1] ?? null} search={shown.search} />}
            {route.params[0] === "glasbox" && <ArgusGlasbox runId={route.params[1] ?? null} />}
            {route.params[0] === "desk" && <ResearchDesk view={route.params[1] ?? null} />}
            {route.params[0] === "projects" && <ArgusProject params={route.params.slice(1)} search={shown.search} />}
            {route.params[0] === "run" && route.params[1] && <ArgusRunPage key={route.params[1]} runId={route.params[1]} />}
            {route.params[0] === "runs" && <RunHistory search={shown.search} />}
            {route.params[0] === "inspector" && <ArgusInspector key={route.params[1] ?? "inspector"} runId={route.params[1] ?? null} companyId={route.params[2] ?? null} fieldId={route.params[3] ?? null} />}
            {route.params[0] === "run-review" && route.params[1] && <ArgusRunSuggestions key={route.params[1]} runId={route.params[1]} />}
            {route.params[0] === "review" && <ArgusReview key={route.params[1] ?? "all"} runId={route.params[1] ?? null} itemKey={route.params[2] ?? null} />}
            {!ARGUS_SCREENS.has(route.params[0]) && (route.params[0] ? <ArgusFlow key={route.params[0]} flowId={route.params[0]} param={route.params[1]} itemKey={route.params[2]} view={route.params[3]} run={route.params[4]} /> : <ArgusView search={shown.search} />)}
          </ArgusMeridianShell>
        )}
        {active === "rdLab" && <ThemeLab shown={shown} onSendUniverse={(to, path) => sendToArgus(to, path)} />}
        {active === "dataHub" && <DataHubOverview />}
        {active === "stewardiq" && (route.params[0] === "companies" ? <EngagementCompanies view={route.params[1]} /> : route.params[0] === "voice" ? <EngagementVoice tab={route.params[1]} /> : route.params[0] === "standards" ? <DeskStandards params={route.params.slice(1)} />
          : route.params[0] === "settings" ? <DeskSettings tab={route.params[1]} /> : route.params[0] === "reports" ? (route.params[1] === "reports" ? <DeskReports id={route.params[2]} /> : route.params[1] === "ledger" || route.params[1] === "outcomes" ? <DeskLedger tab={route.params[1]} /> : route.params[1] === "case-studies" ? <EngagementCaseStudies companyId={route.params[2]} issueId={route.params[3]} /> : <EngagementFigures view={route.params[2]} />) : route.params[0] === "log" ? <DeskLogContact /> : route.params[0] === "tracker" ? <DeskTracker /> : <DeskToday />)}
        {active === "securityMaster" && <SecurityMaster />}
        {active === "checks" && <ChecksPage params={route.params} />}
        {active === "feeds" && <Feeds params={route.params} />}
        {active === "release" && <ReleasePage params={route.params} search={shown.search} />}
        {active === "emergingThemes" && <EmergingThemesDetector radarId={route.params[0] ?? null} />}
        {active === "transition" && <TransitionWorkbench params={route.params} />}
        {active === "transitionBarrier" && <TransitionBarrierAssessment params={route.params} />}
        {active === "portfolios" && !route.params[0] && <PortfolioListPage />}
        {active === "portfolios" && route.params[0] === "alerts" && <AlertsPage />}
        {active === "portfolios" && route.params[0] && route.params[0] !== "alerts" && <AnalyticsPage portfolioId={route.params[0]} view={route.params[1]} compare={new URLSearchParams(shown.search).get("compare")} onSendUniverse={(to, path) => sendToArgus(to, path)} />}
        {onAgent && (
          <Agent selected={agentSelection(route.params)} chat={chat} readOnly={me?.role === "viewer"} onList={() => setPhoneList(true)} focusToken={agentFocus} pendingAsk={agentAsk}
            onPendingAskTaken={() => setAgentAsk(null)} search={active === "reports" ? "?mode=reports" : active === "backgroundAgents" ? "?mode=agents" : shown.search} onSearch={(q) => routerNavigate(`/agent${q}`)}
            onSelect={(s) => (s ? navigate("agent", ...agentParams(s)) : navigate("agent"))} />
        )}
        {active === "stewardship" && <StewardReviewQueue />}
        {active === "engagements" && <Engagements sub={route.params[0]} rest={route.params.slice(1)} search={shown.search} />}
        {active === "drivers" && (route.params[0] ? <DriverPage key={route.params[0]} driverId={route.params[0]} /> : <Drivers />)}
        {active === "research" && <Research params={route.params} />}
        {active === "risks" && <CompanyRisks params={route.params} />}
        {active === "library" && <DataLibrary params={route.params} />}
        {active === "companies" && (!route.params[0] ? <CompaniesPage /> : route.params[1] === "facts" ? <Company companyRef={route.params[0]} /> : route.params[1] === "stewardship" && route.params[2] ? <ContactPage companyRef={route.params[0]} contactId={route.params[2]} /> : <CompanyPage key={route.params[0]} companyRef={route.params[0]} tab={companyTabOf(route.params[1])} />)}
        {active === "proxybeacon" && <ProxyBeacon sub={route.params[0]} search={shown.search} />}
        {active === "whatif" && <WhatIf />}
        </Suspense>
        </ErrorBoundary>
      </WorkbenchShell>
    </div>
    </ScreenTitleContext.Provider>
    </PanelHideContext.Provider>
    </PanelShownContext.Provider>
    </PanelShowContext.Provider>
    </PanelSelectionContext.Provider>
    </AskPanelContext.Provider>
    } /></Routes></NavigationContext.Provider>
  );
}

/** The palette's recent runs: the 50 touched last. */
const newestRuns = (runs: RunManifest[]) => [...runs].sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)).slice(0, 50);

/** Opening ARP lands on the landing page; any other address opens the app as before. */
export function AppEntry() {
  const { pathname } = useLocation();
  useRunBeat();
  return <>{entryTab(`#${pathname}`) === "welcome" ? <Landing /> : <App />}<Tooltips /></>;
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
