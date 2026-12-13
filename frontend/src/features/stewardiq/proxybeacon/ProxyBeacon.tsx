import "../../../styles/proxybeacon.css";
import { useNavigate } from "react-router-dom";
import { ScreenHead } from "../../../components/ScreenHead";
import { SignedInAs } from "../../../components/SignedInAs";
import { Ballots } from "./Ballots";
import { SecLab } from "./SecLab";

const TABS = [
  { id: "ballots", label: "Ballots and grounding", path: "" },
  { id: "lab", label: "SEC lab", path: "/lab" },
] as const;

/** `#/proxybeacon` (Ballots and grounding) and `#/proxybeacon/lab` (SEC lab); `?meeting=<id>` selects a meeting. */
export function ProxyBeacon({ sub, search }: { sub: string | undefined; search: string }) {
  const navigate = useNavigate();
  const tab = sub === "lab" ? "lab" : "ballots";
  const meeting = new URLSearchParams(search).get("meeting");
  const query = meeting ? `?meeting=${encodeURIComponent(meeting)}` : "";
  return (
    <div className="page scr-page pb-page">
      <ScreenHead
        workspace={["StewardIQ", "#/stewardiq"]}
        crumbs={[["ProxyBeacon"]]}
        title="ProxyBeacon"
        lead="Proxy statements checked against the house voting guidelines, with the evidence behind every recommendation. Nothing is sent to a voting platform."
        aside={<SignedInAs compact />}
      />
      <nav className="pb-tabs" aria-label="ProxyBeacon">
        {TABS.map((t) => (
          <a key={t.id} href={`#/proxybeacon${t.path}${query}`} aria-current={t.id === tab ? "page" : undefined}>{t.label}</a>
        ))}
      </nav>
      {tab === "ballots" ? (
        <Ballots key={meeting ?? ""} meetingParam={meeting} />
      ) : (
        <SecLab key={meeting ?? ""} meetingId={meeting} onPick={(id) => navigate(`/proxybeacon/lab?meeting=${encodeURIComponent(id)}`)} />
      )}
    </div>
  );
}
