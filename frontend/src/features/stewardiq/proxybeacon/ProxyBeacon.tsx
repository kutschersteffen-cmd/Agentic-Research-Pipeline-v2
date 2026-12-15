import "../../../styles/proxybeacon.css";
import { useNavigate } from "react-router-dom";
import { ScreenHead } from "../../../components/ScreenHead";
import { SignedInAs } from "../../../components/SignedInAs";
import { Ballots } from "./Ballots";
import { KpiStrip } from "./KpiStrip";
import { Policy } from "./Policy";
import { SecLab } from "./SecLab";
import { Shadow } from "./Shadow";

const TABS = [
  { id: "ballots", label: "Ballots and grounding", path: "" },
  { id: "lab", label: "SEC lab", path: "/lab" },
  { id: "policy", label: "Policy and backtest", path: "/policy" },
  { id: "shadow", label: "Shadow and audit", path: "/shadow" },
] as const;

/** `#/proxybeacon` (Ballots and grounding), `/lab`, `/policy` and `/shadow`; `?meeting=<id>` selects a meeting. */
export function ProxyBeacon({ sub, search }: { sub: string | undefined; search: string }) {
  const navigate = useNavigate();
  const tab = TABS.find((t) => t.id === sub)?.id ?? "ballots";
  const company = new URLSearchParams(search).get("company");
  const meeting = new URLSearchParams(search).get("meeting");
  const query = meeting ? `?meeting=${encodeURIComponent(meeting)}` : "";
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
      {tab === "ballots" && <Ballots company={company} key={search} meetingParam={meeting} />}
      {tab === "lab" && <SecLab key={meeting ?? ""} meetingId={meeting} onPick={(id) => navigate(`/proxybeacon/lab?meeting=${encodeURIComponent(id)}`)} />}
      {tab === "policy" && <Policy meetingParam={meeting} />}
      {tab === "shadow" && <Shadow key={meeting ?? ""} meeting={meeting} />}
    </div>
  );
}
