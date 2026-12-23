import { useEngagements } from "./engagementApi";
import type { State } from "./engagements";

/** The tabs of `#/engagements`, with the number of engagements in each list. */
export function EngagementTabs({ current }: { current: State | "letters" | "case-studies" }) {
  const open = useEngagements("open").data?.length;
  const closed = useEngagements("closed").data?.length;
  const named = (name: string, n: number | undefined) => (n === undefined ? name : `${name}, ${n}`);
  const tabs = [["open", "#/engagements", named("Open", open)], ["closed", "#/engagements/closed", named("Closed", closed)], ["letters", "#/engagements/letters", "Letters"], ["case-studies", "#/engagements/case-studies", "Case studies"]];
  return (
    <nav className="dk-tabs" aria-label="Engagements">
      {tabs.map(([id, href, label]) => <a key={id} href={href} aria-current={id === current ? "page" : undefined}>{label}</a>)}
    </nav>
  );
}
