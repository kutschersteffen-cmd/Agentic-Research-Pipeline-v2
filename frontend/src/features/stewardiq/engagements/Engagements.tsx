import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/engagements.css";
import { useQuery } from "@tanstack/react-query";
import { Navigate } from "react-router-dom";
import { api } from "../../../api/client";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import { errorDetail } from "../proxybeacon/votes";
import { engagementPath } from "../desk/engagements";
import { EngagementsPage, NewEngagementPage, OneEngagement } from "../desk/EngagementsPage";
import { EngagementTabs } from "../desk/EngagementTabs";
import { LettersPage } from "../desk/LettersPage";
import { engagementKeys } from "./api";
import { Universes } from "./Universes";
import { CaseStudyList } from "../case_studies/CaseStudyList";
import { CaseStudyPage } from "../case_studies/CaseStudyPage";

function UniversesTab() {
  const programmes = useQuery({ queryKey: engagementKeys.programmes, queryFn: async () => (await api.listProgrammes()).programmes });
  return (
    <>
      {programmes.isError && <p className="error-text" role="alert">{errorDetail(programmes.error)}</p>}
      {programmes.isPending && <p className="muted loading" role="status">Loading…</p>}
      {programmes.data && <Universes programmes={programmes.data} />}
    </>
  );
}

/** `#/engagements[/closed|/new|/<id>[/prepare|/letter]]` and `/letters[/new|/<id>]` (spec engagement-desk, slices 2 and 6), `#/engagements/universes` (thematic universes, spec
 * stewardiq-stewardos, slice 7) and `#/engagements/case-studies[/<company_id>/<issue_id>]` (spec engagement-case-studies, slice 3).
 * `rest` is what follows `sub`; `?company=&issue=` in `search` is the older address of an engagement. */
export function Engagements({ sub, rest = [], search = "" }: { sub: string | undefined; rest?: string[]; search?: string }) {
  const issue = new URLSearchParams(search).get("issue");
  if (!sub && issue) return <Navigate replace to={engagementPath(issue).slice(1)} />;
  if (!sub || sub === "closed") return <EngagementsPage state={sub ? "closed" : "open"} />;
  if (sub === "new") return <NewEngagementPage search={search} />;
  if (sub === "letters") return <LettersPage id={rest[0]} />;
  if (sub !== "universes" && sub !== "case-studies") return <OneEngagement key={sub} id={sub} view={rest[0]} />;
  return (
    <section className="page scr scr-page eng-page st-meridian">
      <ArgusScreenHead title="Engagements">{sub === "universes" && <a className="st-ghost" href="#/proxybeacon/analytics">Proxy Desk</a>}</ArgusScreenHead>
      {sub === "case-studies" && <EngagementTabs current="case-studies" />}
      {sub === "universes" && <UniversesTab />}
      {sub === "case-studies" && (rest[0] && rest[1] ? <CaseStudyPage key={`${rest[0]}/${rest[1]}`} companyId={rest[0]} issueId={rest[1]} /> : <CaseStudyList />)}
    </section>
  );
}
