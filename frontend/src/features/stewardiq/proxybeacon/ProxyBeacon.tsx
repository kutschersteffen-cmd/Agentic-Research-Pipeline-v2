import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/proxybeacon.css";
import "../../../styles/proxydesk.css";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { SignedInAs } from "../../../components/SignedInAs";
import { Ballots } from "./Ballots";
import { Corrections } from "./Corrections";
import { KpiStrip } from "./KpiStrip";
import { Policy } from "./Policy";
import { reviewKeys, reviewsApi } from "./reviews";
import { SecLab } from "./SecLab";
import { Shadow } from "./Shadow";
import { VerifyResearch } from "./VerifyResearch";
import { VotingStats } from "./VotingStats";

const TABS = [
  { id: "verify", label: "Verify research", path: "" },
  { id: "corrections", label: "Corrections", path: "/corrections" },
  { id: "policy", label: "Policies", path: "/policy" },
  { id: "analytics", label: "Voting Analytics", path: "/analytics" },
] as const;
/** The screens from before the desk, kept behind "More" until the owner decides about them. */
const MORE = [
  { id: "ballots", label: "Ballots and grounding", path: "/ballots" },
  { id: "lab", label: "SEC lab", path: "/lab" },
  { id: "shadow", label: "Shadow and audit", path: "/shadow" },
] as const;

/** `#/proxybeacon` (Verify research; `?meeting=<id>&item=<id>` opens a meeting), `/corrections`, `/policy`, `/analytics` and, under More,
 * `/ballots`, `/lab` and `/shadow`. */
export function ProxyBeacon({ sub, search }: { sub: string | undefined; search: string }) {
  const navigate = useNavigate();
  const active = [...TABS, ...MORE].find((t) => t.id === sub) ?? TABS[0];
  const tab = active.id;
  const params = new URLSearchParams(search);
  const meeting = params.get("meeting");

  return (
    <section className="page scr scr-page pb-page st-meridian pb-argus">
      <ArgusScreenHead screen="ProxyDesk" crumbs={active.label}>
        <SignedInAs compact />
        <a className="st-ghost" href="#/whatif">What-If Simulator</a>
      </ArgusScreenHead>
      <DeskTabs key={tab} tab={tab} meeting={meeting} />
      {tab === "verify" && <div className="pd-page"><VerifyResearch meetingId={meeting} itemId={params.get("item")} /></div>}
      {tab === "corrections" && <div className="pd-page"><Corrections /></div>}
      {tab === "policy" && <Policy meetingParam={meeting} />}
      {tab === "analytics" && <VotingStats />}
      {MORE.some((t) => t.id === tab) && <KpiStrip />}
      {tab === "ballots" && <Ballots key={meeting ?? ""} meetingParam={meeting} />}
      {tab === "lab" && <SecLab key={meeting ?? ""} meetingId={meeting} onPick={(id) => navigate(`/proxybeacon/lab?meeting=${encodeURIComponent(id)}`)} />}
      {tab === "shadow" && <Shadow key={meeting ?? ""} meeting={meeting} />}
    </section>
  );
}

function DeskTabs({ tab, meeting }: { tab: string; meeting: string | null }) {
  const corrections = useQuery({ queryKey: reviewKeys.corrections, queryFn: reviewsApi.corrections, staleTime: 60_000 });
  const query = meeting ? `?meeting=${encodeURIComponent(meeting)}` : "";
  const more = MORE.find((t) => t.id === tab);
  const count = corrections.data?.length;
  return (
    <nav className="pd-tabs" aria-label="ProxyDesk">
      {TABS.map((t) => (
        <a key={t.id} href={`#/proxybeacon${t.path}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}{t.id === "corrections" && count ? ` (${count})` : ""}</a>
      ))}
      <details className="pd-more" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}>
        <summary aria-current={more ? "page" : undefined}>{more?.label ?? "More"}</summary>
        <div>{MORE.map((t) => <a key={t.id} href={`#/proxybeacon${t.path}${query}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}</a>)}</div>
      </details>
    </nav>
  );
}
