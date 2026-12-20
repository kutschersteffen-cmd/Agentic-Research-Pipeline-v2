import "../../../styles/argusScreens.css";
import "../../../styles/proxybeacon.css";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { ScreenHead } from "../../../components/ScreenHead";
import { SignedInAs } from "../../../components/SignedInAs";
import { Ballots } from "./Ballots";
import { KpiStrip } from "./KpiStrip";
import { Policy } from "./Policy";
import { SecLab } from "./SecLab";
import { Shadow } from "./Shadow";
import { VotingAnalytics } from "./VotingAnalytics";

const TABS = [
  { id: "ballots", label: "Ballots and grounding", path: "" },
  { id: "analytics", label: "Analytics & Studio", path: "/analytics" },
  { id: "lab", label: "SEC lab", path: "/lab" },
  { id: "policy", label: "Policy and backtest", path: "/policy" },
  { id: "shadow", label: "Shadow and audit", path: "/shadow" },
] as const;

/** `#/proxybeacon` (Ballots and grounding), `/analytics`, `/lab`, `/policy` and `/shadow`; `?meeting=<id>` selects a meeting. */
export function ProxyBeacon({ sub, search }: { sub: string | undefined; search: string }) {
  const navigate = useNavigate();
  const [activeDashName, setActiveDashName] = useState("Overview");
  const tab = TABS.find((t) => t.id === sub)?.id ?? "ballots";
  const meeting = new URLSearchParams(search).get("meeting");
  const query = meeting ? `?meeting=${encodeURIComponent(meeting)}` : "";

  if (tab === "analytics") {
    return (
      <section className="page scr scr-page pb-page pb-argus">
        <ArgusScreenHead screen="ProxyDesk" crumbs={activeDashName}>
          <SignedInAs compact />
          <a className="vs-ghost" href="#/whatif">What-If Simulator</a>
        </ArgusScreenHead>
        <VotingAnalytics onActiveDashboardName={setActiveDashName} />
      </section>
    );
  }

  return (
    <div className="page scr-page pb-page">
      <ScreenHead
        workspace={["StewardIQ", "#/stewardiq"]}
        crumbs={[["ProxyBeacon"]]}
        title="ProxyBeacon"
        lead="Proxy statements checked against the house voting guidelines, with the evidence behind every recommendation. Nothing is sent to a voting platform."
        aside={<><SignedInAs compact /> <a className="button-link secondary" href="#/whatif">What-If Simulator</a></>}
      />
      <KpiStrip />
      <nav className="pb-tabs" aria-label="ProxyBeacon">
        {TABS.map((t) => (
          <a key={t.id} href={`#/proxybeacon${t.path}${query}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}</a>
        ))}
      </nav>
      {tab === "ballots" && <Ballots key={meeting ?? ""} meetingParam={meeting} />}
      {tab === "lab" && <SecLab key={meeting ?? ""} meetingId={meeting} onPick={(id) => navigate(`/proxybeacon/lab?meeting=${encodeURIComponent(id)}`)} />}
      {tab === "policy" && <Policy meetingParam={meeting} />}
      {tab === "shadow" && <Shadow key={meeting ?? ""} meeting={meeting} />}
    </div>
  );
}
