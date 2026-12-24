import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/proxybeacon.css";
import "../../../styles/proxydesk.css";
import "../../../styles/policyengine.css";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { Corrections } from "./Corrections";
import { POLICY_VIEWS } from "./guidelines";
import { Policies } from "./Policies";
import { policyPath } from "./policies";
import { Policy } from "./Policy";
import { reviewKeys, reviewsApi } from "./reviews";
import { VerifyResearch } from "./VerifyResearch";
import { VotingAnalytics } from "../voting/VotingAnalytics";

const TABS = [
  { id: "verify", label: "Verify research", path: "" },
  { id: "corrections", label: "Corrections", path: "/corrections" },
  { id: "policy", label: "Voting Policy Engine", path: "/policy" },
  { id: "analytics", label: "Voting Analytics", path: "/analytics" },
] as const;

/** `#/proxybeacon` (Verify research; `?meeting=<id>&item=<id>` opens a meeting), `/corrections`, `/policy` and `/analytics`. */
export function ProxyBeacon({ sub, search }: { sub: string | undefined; search: string }) {
  const active = TABS.find((t) => t.id === sub) ?? TABS[0];
  const tab = active.id;
  const params = new URLSearchParams(search);
  const meeting = params.get("meeting");

  return (
    <section className="page scr scr-page pb-page st-meridian pb-argus">
      <ArgusScreenHead title={active.label} />
      <DeskTabs tab={tab} />
      {tab === "verify" && <div className="pd-page"><VerifyResearch meetingId={meeting} itemId={params.get("item")} /></div>}
      {tab === "corrections" && <div className="pd-page"><Corrections /></div>}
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
  const corrections = useQuery({ queryKey: reviewKeys.corrections, queryFn: reviewsApi.corrections, staleTime: 60_000 });
  const count = corrections.data?.length;
  return (
    <nav className="pd-tabs" aria-label="Proxy Desk">
      {TABS.map((t) => (
        <a key={t.id} href={`#/proxybeacon${t.path}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}{t.id === "corrections" && count ? ` (${count})` : ""}</a>
      ))}
      <a className="pd-whatif" href="#/whatif">What-If Simulator</a>
    </nav>
  );
}
