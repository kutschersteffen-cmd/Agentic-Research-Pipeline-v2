import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/engagements.css";
import { Navigate } from "react-router-dom";
import { engagementPath } from "../desk/engagements";
import { EngagementsPage, NewEngagementPage, OneEngagement } from "../desk/EngagementsPage";
import { LettersPage } from "../desk/LettersPage";

/** `#/engagements[/closed|/new|/<id>[/prepare|/letter]]` and `/letters[/new|/<id>]` (spec engagement-desk, slices 2 and 6). `#/engagements/case-studies[/<company_id>/<issue_id>]` is the older address of the case studies.
 * `rest` is what follows `sub`; `?company=&issue=` in `search` is the older address of an engagement. */
export function Engagements({ sub, rest = [], search = "" }: { sub: string | undefined; rest?: string[]; search?: string }) {
  const issue = new URLSearchParams(search).get("issue");
  if (!sub && issue) return <Navigate replace to={engagementPath(issue).slice(1)} />;
  if (!sub || sub === "closed") return <EngagementsPage state={sub ? "closed" : "open"} />;
  if (sub === "new") return <NewEngagementPage search={search} />;
  if (sub === "letters") return <LettersPage id={rest[0]} />;
  if (sub === "case-studies") return <Navigate replace to={["/stewardiq/reports/case-studies", ...rest.map(encodeURIComponent)].join("/")} />;
  return <OneEngagement key={sub} id={sub} view={rest[0]} />;
}
