import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { useRuns } from "../lib/hubData";
import { label as runLabel } from "../lib/argusStart";
import { WORKSPACES } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { useMe, useReviewer } from "../lib/reviewer";
import { ACTIVE_STATUSES } from "../lib/runs";
import { SIDEBAR_ORDER, currentHref, sidebarGroupsFor, sidebarWorkspace, type SidebarLink } from "../lib/sidebar";
import { useTheme } from "../lib/theme";
import { ReviewerField } from "./ReviewerField";
import { SignedInAs } from "./SignedInAs";
import { WorkspaceIcon } from "./WorkspaceIcon";

const mac = /Mac|iPhone|iPad/.test(navigator.userAgent);

// The pixel "ARP" lockup, as the landing page draws it.
const LOCKUP =
  "M14 2h10v10h-10zM38 2h10v10h-10zM2 14h10v10h-10zM50 14h10v10h-10zM2 26h10v10h-10zM14 26h10v10h-10zM26 26h10v10h-10zM38 26h10v10h-10zM50 26h10v10h-10zM2 38h10v10h-10zM50 38h10v10h-10zM2 50h10v10h-10zM50 50h10v10h-10zM74 2h10v10h-10zM86 2h10v10h-10zM98 2h10v10h-10zM110 2h10v10h-10zM74 14h10v10h-10zM122 14h10v10h-10zM74 26h10v10h-10zM86 26h10v10h-10zM98 26h10v10h-10zM110 26h10v10h-10zM74 38h10v10h-10zM110 38h10v10h-10zM74 50h10v10h-10zM122 50h10v10h-10zM146 2h10v10h-10zM158 2h10v10h-10zM170 2h10v10h-10zM182 2h10v10h-10zM146 14h10v10h-10zM194 14h10v10h-10zM146 26h10v10h-10zM158 26h10v10h-10zM170 26h10v10h-10zM182 26h10v10h-10zM146 38h10v10h-10zM146 50h10v10h-10z";

// 16 px line icons by href; every other screen gets the list icon.
const ICONS: Record<string, string> = {
  "#/home": "M2 7.5 8 2.5l6 5M3.5 6.5v7h9v-7",
  "#/review": "M2 9h3.5l1 1.5h3L11 9h3M2 9l1.5-5.5h9L14 9v4.5H2z",
  "#/argus": "M2.5 2.5h4v4h-4zM9.5 2.5h4v4h-4zM2.5 9.5h4v4h-4zM9.5 9.5h4v4h-4z",
  "#/argus/new": "M8 3v10M3 8h10",
  "#/argus/monitor": "M1.5 8h3l2-4.5 3 9 2-4.5h3",
  "#/argus/review": "M3 8.5l3.2 3L13 4.5",
  "#/argus/inspector": "M2.5 2.5v11h11M5 10l2.5-3 2 2L13 5",
  "#/argus/desk": "M2.5 3h11v7.5H8l-3 2.5v-2.5H2.5z",
  "#/argus/ledger": "M3.5 2h9v12h-9zM6 5.5h4M6 8h4M6 10.5h2.5",
};
const OVERVIEW = ICONS["#/argus"];
const LIST = "M3 4h10M3 8h10M3 12h6";

function LineIcon({ d }: { d: string }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

/** One sidebar link. Its name shows as a tooltip when the sidebar is compact; a count sits at the right (a dot when compact). */
function Row({ href, label, icon, count, tone = "ink", current }: { href: string; label: string; icon: ReactNode; count?: number | null; tone?: "ink" | "amber"; current: boolean }) {
  return (
    <div className="app-row">
      <a href={href} aria-current={current ? "page" : undefined}>
        {icon}
        <span className="app-row-label">{label}</span>
        {count ? <span className={`app-count app-count-${tone}`}>{count}</span> : null}
      </a>
      <span role="tooltip" className="app-tip">{label}</span>
    </div>
  );
}

/** The sun (shown in dark, offers light) or the moon (shown in light, offers dark). */
export function ThemeToggle() {
  const [theme, toggle] = useTheme();
  const toLight = theme === "dark";
  return (
    <button type="button" className="app-theme" aria-label={toLight ? "Switch to light theme" : "Switch to dark theme"} onClick={toggle}>
      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" aria-hidden="true">
        {toLight ? (
          <>
            <circle cx="8" cy="8" r="3" />
            <path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1" />
          </>
        ) : (
          <path d="M13.5 9.6A5.7 5.7 0 0 1 6.4 2.5a5.7 5.7 0 1 0 7.1 7.1Z" />
        )}
      </svg>
    </button>
  );
}

/** The app's navigation: one sidebar (240 px; icons only from 1279 px down; a drawer behind a phone bar at 640 px and less).
 * `hash` is the current address (`#/...`), `needsYou` the total of `GET /api/waiting` (null when unknown). */
export function AppSidebar({ hash, needsYou, onSearch }: { hash: string; needsYou: number | null; onSearch: () => void }) {
  const me = useMe();
  const [reviewer, setReviewer] = useReviewer();
  // Signed in, the verified name is the reviewer: flows that still send the typed name (voting) record it.
  useEffect(() => {
    if (me && reviewer !== me.name) setReviewer(me.name);
  }, [me, reviewer, setReviewer]);

  const { runs } = useRuns();
  const items = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) }).data ?? [];
  const openIn = (runTypes: readonly string[]) => items.filter((i) => runTypes.includes(i.run_type)).length;

  const current = sidebarWorkspace(hash);
  const groups = sidebarGroupsFor(current);
  const others = SIDEBAR_ORDER.filter((id) => id !== current.id).map((id) => WORKSPACES.find((w) => w.id === id)!);
  const start: SidebarLink[] = [["#/home", "Home"], ["#/review", "Needs you"]];
  const all: SidebarLink[] = [...start, ...groups.flatMap((g) => g.links), ...others.map((w): SidebarLink => [`#/${w.id}`, w.short ?? w.name])];
  const here = currentHref(hash, all.map(([href]) => href));
  const hereLabel = all.find(([href]) => href === here)?.[1];

  const argusRunning = (runs ?? []).filter((r) => r.run_type === "extraction" && ACTIVE_STATUSES.has(r.status)).length;
  const running = (runs ?? []).filter((r) => r.status === "running").sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  const newest = running[0];
  const done = newest && newest.company_count > 0 ? Math.floor((100 * (newest.completed_count + newest.failed_count)) / newest.company_count) : null;
  const linkCount = (href: string) => (href === "#/argus/monitor" ? argusRunning : href === "#/argus/review" ? openIn(["extraction", "transition_plan"]) : null);

  // The phone's drawer. Closing it, however it closes, puts focus back on its button.
  const [open, setOpen] = useState(false);
  const navRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    menuRef.current?.focus();
  };
  useEffect(() => {
    if (!open) return;
    navRef.current?.querySelector<HTMLElement>("a")?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  useEffect(() => {
    const off = () => setOpen(false);
    window.addEventListener("hashchange", off);
    return () => window.removeEventListener("hashchange", off);
  }, []);

  // The selection indicator sits under the current row and slides to the next one.
  const [top, setTop] = useState<number | null>(null);
  useLayoutEffect(() => {
    const place = () => {
      const nav = navRef.current;
      const row = nav?.querySelector<HTMLElement>('a[aria-current="page"]');
      setTop(nav && row && row.offsetParent ? row.getBoundingClientRect().top - nav.getBoundingClientRect().top + nav.scrollTop : null);
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  });

  const icon = (href: string) => <LineIcon d={ICONS[href] ?? (href === `#/${current.id}` ? OVERVIEW : LIST)} />;

  return (
    <>
      <header className="app-phonebar">
        <button ref={menuRef} type="button" className="app-phonebar-menu" aria-label="Open navigation" aria-expanded={open} aria-controls="app-sidebar" onClick={() => setOpen(true)}>
          <LineIcon d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11" />
        </button>
        <span className="app-phonebar-where">
          {current.short ?? current.name}
          {hereLabel && <span> / {hereLabel}</span>}
        </span>
      </header>
      {open && <div className="app-scrim" onClick={close} aria-hidden="true" />}
      <nav id="app-sidebar" ref={navRef} className={open ? "app-sidebar app-sidebar-open" : "app-sidebar"} aria-label="Main" role={open ? "dialog" : undefined} aria-modal={open || undefined} onClick={(e) => (e.target as HTMLElement).closest("a") && open && close()}>
        {top !== null && <span className="app-sidebar-indicator" aria-hidden="true" style={{ top }} />}
        <div className="app-head">
          <a className="app-brand" href="#/home">
            <svg viewBox="0 0 206 62" role="img" aria-label="ARP">
              <path fill="currentColor" d={LOCKUP} />
              <rect x="26" y="2" width="10" height="10" fill="var(--brand-apex)" />
            </svg>
          </a>
          <button type="button" className="app-search" aria-label="Search or ask (Ctrl K)" aria-keyshortcuts="Control+K Meta+K" onClick={onSearch}>
            <kbd aria-hidden="true">{mac ? "⌘K" : "Ctrl K"}</kbd>
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" aria-hidden="true">
              <circle cx="7" cy="7" r="4.5" />
              <path d="M10.5 10.5 14 14" />
            </svg>
          </button>
        </div>
        <Row href="#/home" label="Home" icon={icon("#/home")} current={here === "#/home"} />
        <Row href="#/review" label="Needs you" icon={icon("#/review")} count={needsYou} tone="amber" current={here === "#/review"} />
        {groups.map((g) => (
          <div key={g.title} className="app-group">
            <p className="app-gt">{g.title}</p>
            {g.links.map(([href, label]) => (
              <Row key={href} href={href} label={label} icon={icon(href)} count={linkCount(href)} current={here === href} />
            ))}
          </div>
        ))}
        <div className="app-group">
          <p className="app-gt">Workspaces</p>
          {others.map((w) => (
            <Row key={w.id} href={`#/${w.id}`} label={w.short ?? w.name} icon={<WorkspaceIcon id={w.id} hot={openIn(w.runTypes) > 0} />} count={openIn(w.runTypes)} tone="amber" current={here === `#/${w.id}`} />
          ))}
        </div>
        <div className="app-foot">
          {newest && (
            <a className="app-run" href={newest.run_type === "extraction" ? `#/argus/monitor/${newest.run_id}` : `#/history/${newest.run_id}`}>
              <span className="app-run-line">
                <span>{running.length} {running.length === 1 ? "run" : "runs"} · {runLabel(newest)}</span>
                {done !== null && <span>{done} %</span>}
              </span>
              <span className="app-run-bar" aria-hidden="true">
                <i style={{ width: `${done ?? 0}%` }} />
              </span>
            </a>
          )}
          <div className="app-account">
            {!me && <ReviewerField hint={false} />}
            <SignedInAs />
            <ThemeToggle />
          </div>
        </div>
      </nav>
    </>
  );
}
