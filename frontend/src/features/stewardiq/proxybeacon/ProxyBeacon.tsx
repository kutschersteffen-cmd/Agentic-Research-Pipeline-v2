import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/proxybeacon.css";
import "../../../styles/proxydesk.css";
import "../../../styles/policyengine.css";
import "../../../styles/deskpages.css";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { Audit } from "./desk/Audit";
import { DESK_TABS, DeskTabs } from "./DeskTabs";
import { Overview } from "./desk/Overview";
import { Research } from "./desk/Research";
import { POLICY_TABS } from "./guidelines";
import { Policies } from "./Policies";
import { Policy } from "./Policy";
import { useQuery } from "@tanstack/react-query";
import { Icon } from "../../../components/Icon";
import { voteKeys, votesApi } from "./votes";
import { VotingAnalytics } from "../voting/VotingAnalytics";

type TabId = (typeof DESK_TABS)[number]["id"];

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
  const active = DESK_TABS.find((t) => t.id === tab)!;

  return (
    <section className="page scr scr-page pb-page st-meridian pb-argus">
      <ArgusScreenHead title={active.label} />
      <DeskTabs tab={tab} />
      {tab === "overview" && <div className="pd-page"><Overview /></div>}
      {tab === "research" && <div className="pd-page"><Research meetingId={meeting} itemId={params.get("item")} /></div>}
      {tab === "audit" && <div className="pd-page"><Audit view={sub === "corrections" ? "corrections" : params.get("view")} /></div>}
      {tab === "policy" && <PolicyTab params={params} meeting={meeting} />}
      {tab === "analytics" && <VotingAnalytics />}
    </section>
  );
}

const POLICY_TAB_LABELS: [tab: string, label: string][] = [["rules", "Rules"], ["positions", "Positions"], ["mandates", "Client mandates"], ["seasons", "Season test"], ["tests", "Rule tests"]];

/** Above the tabs of the policy: which policy is in force and the way to the What-If Simulator. */
function PolicyHead() {
  const policy = useQuery({ queryKey: voteKeys.policy, queryFn: votesApi.policy });
  const p = policy.data;
  const last = p?.activations.at(-1);
  return (
    <div className="pb-head">
      <p className="pb-force">House policy
        {p && <><span className="pb-ok"><Icon name="Done" />In force</span><small className="muted">{p.active_version === 0 || !last ? "Bundled draft, not an approved house policy" : `Version ${p.active_version}, activated by ${last.approved_by}`}</small></>}
      </p>
      <a className="button-link secondary" href="#/whatif"><Icon name="Analytics" />What-If Simulator</a>
    </div>
  );
}

/** The tabs of the Voting Policy Engine; the version of the address stays when a tab is changed. */
function PolicyTabs({ tab, version }: { tab: string; version: number | null }) {
  const href = (t: string) => `#/proxybeacon/policy${t === "rules" ? "" : `?tab=${t}`}${version === null ? "" : `${t === "rules" ? "?" : "&"}version=${version}`}`;
  return (
    <nav className="tabs pd-policy-tabs" aria-label="Voting Policy Engine">
      {POLICY_TAB_LABELS.map(([t, label]) => <a key={t} href={href(t)} aria-current={t === tab ? "page" : undefined}>{label}</a>)}
    </nav>
  );
}

/** The policies: `Rules` (the cards and the rules engine) and, as `?tab=positions|mandates|seasons|tests`, the position table, the client mandates,
 * the season test and the rule tests. `?view=backtest` is the comparison of policies. */
function PolicyTab({ params, meeting }: { params: URLSearchParams; meeting: string | null }) {
  const version = params.has("version") ? Number(params.get("version")) : null;
  const tab = POLICY_TABS.find((v) => v === params.get("tab"));
  if (params.get("view") === "backtest") return <div className="pd-page"><Policies version={version} view="backtest" /></div>;
  return (
    <>
      <div className="pd-page">{tab && <PolicyHead />}<PolicyTabs tab={tab ?? "rules"} version={version} /></div>
      {tab ? <Policy key={`${tab} ${version}`} meetingParam={meeting} initialView={tab} rulesVersion={version} /> : <div className="pd-page"><Policies version={version} view={null} /></div>}
    </>
  );
}
