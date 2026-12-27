import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/engagements.css";
import { useQuery } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { LoadError } from "../../../components/LoadError";
import { engagementPath } from "../desk/engagements";
import { EngagementsPage, NewEngagementPage, OneEngagement } from "../desk/EngagementsPage";
import { LettersPage } from "../desk/LettersPage";
import { engagementKeys } from "./api";
import { Universes } from "./Universes";

function UniversesTab() {
  const programmes = useQuery({ queryKey: engagementKeys.programmes, queryFn: async () => (await api.listProgrammes()).programmes });
  return (
    <>
      {programmes.isError && <LoadError what="The engagement programmes" error={programmes.error} />}
      {programmes.isPending && <p className="muted loading" role="status">Loading…</p>}
      {programmes.data && <Universes programmes={programmes.data} />}
    </>
  );
}

/** `#/engagements[/closed|/new|/<id>[/prepare|/letter]]` and `/letters[/new|/<id>]` (spec engagement-desk, slices 2 and 6), `#/engagements/universes` (thematic universes, spec
 * stewardiq-stewardos, slice 7). `#/engagements/case-studies[/<company_id>/<issue_id>]` is the older address of the case studies.
 * `rest` is what follows `sub`; `?company=&issue=` in `search` is the older address of an engagement. */
export function Engagements({ sub, rest = [], search = "" }: { sub: string | undefined; rest?: string[]; search?: string }) {
  const issue = new URLSearchParams(search).get("issue");
  if (!sub && issue) return <Navigate replace to={engagementPath(issue).slice(1)} />;
  if (!sub || sub === "closed") return <EngagementsPage state={sub ? "closed" : "open"} />;
  if (sub === "new") return <NewEngagementPage search={search} />;
  if (sub === "letters") return <LettersPage id={rest[0]} />;
  if (sub === "case-studies") return <Navigate replace to={["/stewardiq/reports/case-studies", ...rest.map(encodeURIComponent)].join("/")} />;
  if (sub !== "universes") return <OneEngagement key={sub} id={sub} view={rest[0]} />;
  return (
    <section className="page scr scr-page eng-page st-meridian">
      <ScreenHead reportTitle title="Thematic universes" above={[{ label: "Engagements", href: "#/engagements" }]} aside={<a className="st-ghost" href="#/proxybeacon/analytics">Proxy Desk</a>} />
      <UniversesTab />
    </section>
  );
}
