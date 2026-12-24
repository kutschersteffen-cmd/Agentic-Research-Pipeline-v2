import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/proxybeacon.css";
import "../../../styles/proxydesk.css";
import "../../../styles/policyengine.css";
import "../../../styles/deskpages.css";
import { useNavigate } from "react-router-dom";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { Audit } from "./desk/Audit";
import { CsvButtons } from "./desk/CsvButtons";
import { Overview } from "./desk/Overview";
import { Research } from "./desk/Research";
import { POLICY_VIEWS } from "./guidelines";
import { Policies } from "./Policies";
import { policyPath } from "./policies";
import { Policy } from "./Policy";
import { VotingAnalytics } from "../voting/VotingAnalytics";

const TABS = [
  { id: "overview", label: "Overview & Ingestion", path: "" },
  { id: "research", label: "Research & Ballot", path: "/research" },
  { id: "policy", label: "Voting Policy Engine", path: "/policy" },
  { id: "audit", label: "Audit Trail & Export", path: "/audit" },
  { id: "analytics", label: "Voting Analytics", path: "/analytics" },
] as const;
type TabId = (typeof TABS)[number]["id"];

/** The view an address opens: `?meeting=` opens Research & Ballot, `/corrections` the corrections of Audit Trail & Export, and the older
 * `/ballots`, `/lab` and `/shadow` the Overview (or Research with their meeting). */
function viewOf(sub: string | undefined, meeting: string | null): TabId {
  if (sub === "research" || ((sub === undefined || ["ballots", "lab", "shadow"].includes(sub)) && meeting)) return "research";
  if (sub === "audit" || sub === "corrections") return "audit";
  if (sub === "policy" || sub === "analytics") return sub;
  return "overview";
}

/** `#/proxybeacon` (Overview & Ingestion), `/research?meeting=<id>&item=<id>`, `/policy`, `/audit` (`?view=corrections`) and `/analytics`. */
export function ProxyBeacon({ sub, search }: { sub: string | undefined; search: string }) {
  const params = new URLSearchParams(search);
  const meeting = params.get("meeting");
  const tab = viewOf(sub, meeting);
  const active = TABS.find((t) => t.id === tab)!;

  return (
    <section className="page scr scr-page pb-page st-meridian pb-argus">
      <ArgusScreenHead title={active.label}>{(tab === "overview" || tab === "research") && <CsvButtons only="copy" />}</ArgusScreenHead>
      <DeskTabs tab={tab} />
      {tab === "overview" && <div className="pd-page"><Overview /></div>}
      {tab === "research" && <div className="pd-page"><Research meetingId={meeting} itemId={params.get("item")} /></div>}
      {tab === "audit" && <div className="pd-page"><Audit view={sub === "corrections" ? "corrections" : params.get("view")} /></div>}
      {tab === "policy" && <PolicyTab params={params} meeting={meeting} />}
      {tab === "analytics" && <VotingAnalytics />}
    </section>
  );
}

/** The policies; `?view=guidelines|rules|seasons|whatif` opens the details behind one: position texts, mandates, rules with their tests. */
function PolicyTab({ params, meeting }: { params: URLSearchParams; meeting: string | null }) {
  const navigate = useNavigate();
  const version = params.has("version") ? Number(params.get("version")) : null;
  const details = POLICY_VIEWS.find((v) => v === params.get("view"));
  if (!details) return <div className="pd-page"><Policies version={version} view={params.get("view")} /></div>;
  return (
    <>
      <div className="pd-page"><div className="pd-bar"><button type="button" className="secondary" onClick={() => navigate(version === null ? "/proxybeacon/policy" : policyPath(version))}>{version === null ? "All policies" : "Back to the policy"}</button></div></div>
      <Policy key={`${details} ${version}`} meetingParam={meeting} initialView={details} rulesVersion={version} />
    </>
  );
}

function DeskTabs({ tab }: { tab: string }) {
  return (
    <nav className="pd-tabs" aria-label="Proxy Desk">
      {TABS.map((t) => (
        <a key={t.id} href={`#/proxybeacon${t.path}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}</a>
      ))}
      <a className="pd-whatif" href="#/whatif">What-If Simulator</a>
    </nav>
  );
}
