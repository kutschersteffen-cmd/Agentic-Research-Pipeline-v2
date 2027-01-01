// One meaning, one icon, everywhere (DESIGN.md, "Icons"). The drawings come from Lucide; the main sidebar keeps its own (lineIcons.ts).
// Add a meaning here rather than importing a drawing in a component.
import {
  ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ArrowUpDown, AtSign, Ban, Blocks, BookOpenText, Building2, CalendarClock, CalendarDays, Calculator, ChartColumn, ChartPie, Check, ChevronRight, ChevronsUp, CircleAlert, CircleCheck,
  CircleDashed, CircleX, ClipboardCheck, ClockAlert, Coins, Copy, Download, ExternalLink, Eye, Factory, FileText, Image, Folder, Gavel, Globe, Handshake,
  History, Info, Landmark, LayoutDashboard, Leaf, ListChecks, ListFilter, LoaderCircle, Mail, MessagesSquare, Mic, Microscope, Minus, Network, NotebookPen, Palette, Pencil,
  Phone, Play, Plus, RefreshCw, Route, Save, Scale, ScrollText, Search, Send, Shield, ShieldCheck, ShieldX, SlidersHorizontal, Square, Stamp, Table2, Target,
  TextSearch, Trash2, TrendingUp, TriangleAlert, Undo2, Upload, User, Users, UsersRound, Vote, Waypoints, X,
} from "lucide-react";

export const ICONS = {
  // Things
  Company: Building2, Document: FileText, Report: BookOpenText, Portfolio: ChartPie, Theme: Waypoints, Project: Folder, Person: User, Team: Users, Date: CalendarDays,
  Policy: ScrollText, Rule: Gavel, Criterion: ListFilter, Filter: ListFilter, Exception: ShieldX, Standard: Scale, Target, Region: Globe, Committee: UsersRound, Auditor: Stamp, Vote,
  // Contacts
  Engagement: Handshake, Call: Phone, Meeting: MessagesSquare, Letter: Mail, "E-mail": AtSign, "Shareholder meeting": Landmark, Escalation: ChevronsUp, Note: NotebookPen, Voice: Mic,
  // Topics
  ESG: Leaf, Emissions: Factory, Transition: Route, Finance: Coins, Market: TrendingUp, Security: Shield,
  // Screens
  Overview: LayoutDashboard, Results: Table2, Calculation: Calculator, Analytics: ChartColumn, Review: ClipboardCheck, Progress: ListChecks, History, Research: Microscope,
  Source: TextSearch, Settings: SlidersHorizontal, Graph: Network, Activities: Blocks,
  // Actions
  Add: Plus, Start: Play, Stop: Square, Image, Next: ArrowRight, Deeper: ChevronRight, Back: ArrowLeft, Search, Upload, Download, Edit: Pencil, Copy, Undo: Undo2, Save, Send, Remove: Trash2, Refresh: RefreshCw,
  Approve: Check, Reject: X, Exclude: Ban, Style: Palette, Sort: ArrowUpDown, "Sorted up": ArrowUp, "Sorted down": ArrowDown, Check: ShieldCheck, Watch: Eye, "Open elsewhere": ExternalLink,
  // Status
  Done: CircleCheck, Running: LoaderCircle, "Waiting for you": CircleAlert, Planned: CalendarClock, "Not started": CircleDashed, Failed: CircleX, Stopped: Minus, Outdated: ClockAlert,
  Alert: TriangleAlert, Info,
} as const;

export type IconName = keyof typeof ICONS;

/** The icon of a page, by the name its pane or tab shows. A name that is not here gets no icon; the level under a page in a left pane has none (`.branch`). */
export const PAGE_ICONS: Partial<Record<string, IconName>> = {
  Overview: "Overview", Companies: "Company", "Extraction Profile": "Settings", Check: "Check", Progress: "Progress", Review: "Review", Results: "Results", Calculations: "Calculation", Inspector: "Source",
  "Open reviews": "Review", "Run history": "History", "Research Desk": "Research", Documents: "Document", Setup: "Settings", Workbench: "Source", Runs: "History", Calibration: "Check",
  "Themes & Radar": "Theme", "Theme Graph": "Graph", Activities: "Activities", Schema: "Settings",
  Research: "Research",
  Collection: "Report", "All risks": "Alert", "Similar risks": "Theme", "By sector": "Portfolio", "By company": "Company",
  Portfolios: "Portfolio", "Portfolio Analytics": "Analytics", "Alerts & Rules": "Alert", Holdings: "Results", "Sectors & regions": "Portfolio", ESG: "ESG",
  "Financed emissions": "Emissions", Exclusions: "Exclude", "Engagement & alerts": "Alert",
  Today: "Date", Engagements: "Engagement", Reports: "Report", Standards: "Standard", "Proxy Desk": "Vote",
  "Review Queue": "Review", Settings: "Settings",
  "Reference Library": "Report", "Reference Tables": "Results", "Schema Workbench": "Settings", "Transition Barriers": "Exclude", "Plan Assessments": "Transition", Benchmarks: "Target",
  "Outlook & Tracker": "Meeting", "VOICE influence": "Voice", Feeds: "Refresh", "Security Master": "Security", Release: "Approve", "Data Checks": "Check", "Data Library": "Report",
  Ledger: "Results", Filings: "Document", Transition: "Transition", Stewardship: "Engagement", "Log contact": "Note", "Start engagement": "Start", "Use in RFP Q&A": "Letter", "Extract missing values": "Source", "Export fact sheet": "Download", Export: "Download",
  "All companies": "Company", Presentations: "Analytics", "RFP answers": "Letter", "Standard reports": "Report", "Background agents": "Refresh", Tasks: "Note",
};

/** The colour of each page in a left pane. A page has one colour wherever it stands, and never the one of the page above it (Icon.test.tsx). */
const HUES: Record<string, string[]> = {
  violet: ["Overview", "Results", "Research Desk", "Today", "Reports", "Reference Library", "Portfolios", "All companies", "Presentations", "All risks"],
  sea: ["Companies", "Review", "Themes & Radar", "Theme Graph", "Standards", "Schema Workbench", "Feeds", "Portfolio Analytics", "RFP answers", "Similar risks", "Tasks"],
  plum: ["Reference Tables", "Extraction Profile", "Inspector", "Activities", "Engagements", "Proxy Desk", "Transition Barriers", "Security Master", "Alerts & Rules", "Standard reports", "Research", "By sector"],
  moss: ["Check", "Open reviews", "Schema", "VOICE influence", "Review Queue", "Plan Assessments", "Release", "Background agents", "Collection"],
  slate: ["Data Checks", "Progress", "Run history", "Outlook & Tracker", "Settings", "Benchmarks", "Data Library", "By company"],
};
const PAGE_HUES = new Map(Object.entries(HUES).flatMap(([hue, pages]) => pages.map((page) => [page, hue] as const)));
/** The colour of a page's icon in a left pane, as a CSS variable. */
export const pageColor = (page: string): string | undefined => PAGE_HUES.has(page) ? `var(--page-${PAGE_HUES.get(page)})` : undefined;

/** The kind of a run, by its type. */
export const RUN_ICONS: Partial<Record<string, IconName>> = {
  extraction: "Source", discovery: "Search", theme: "Theme", emerging_themes: "Theme", transition_plan: "Transition", transition_barrier_refresh: "Exclude",
  transition_barrier_derivation: "Exclude", taxonomy_research: "Standard", authority_taxonomy: "Standard", identity: "Company", rfp: "Letter", report_draft: "Letter", calibration: "Check",
};

/** What a task of the Inbox is about, by the start of its id (backend `arp/api/inbox/`). */
const TASK_ICONS: [string, IconName][] = [
  ["items:discovered_document", "Document"], ["values:", "Source"], ["theme:", "Company"], ["rfp:", "Letter"], ["steward:triage_item:capture", "Voice"], ["steward:triage_item:voice", "Engagement"],
  ["steward:triage_item:commitment", "Date"], ["steward:triage_item:e6", "Letter"], ["steward:", "Engagement"], ["run:", "Failed"], ["data_state:", "Outdated"],
];
export const taskIcon = (id: string): IconName => TASK_ICONS.find(([start]) => id.startsWith(start))?.[1] ?? "Note";
