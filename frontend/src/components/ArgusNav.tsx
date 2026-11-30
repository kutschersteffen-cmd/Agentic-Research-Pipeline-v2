import { ARGUS_TABS, argusTab } from "../lib/argusNav";

/** The Argus tab row: Overview, New extraction, Research Desk, Company ledger, Walkthrough, Extraction settings. */
export function ArgusNav({ active, params }: { active: string; params: string[] }) {
  const current = argusTab(active, params);
  return (
    <nav className="sub-nav hub-nav" aria-label="Argus">
      {ARGUS_TABS.map((t) => (
        <a key={t.id} href={t.href} className={t.id === current ? "nav-tab active" : "nav-tab"} aria-current={t.id === current ? "page" : undefined}>
          {t.label}
        </a>
      ))}
    </nav>
  );
}
