import "../../../styles/caseStudies.css";
import { Frame } from "../desk/DeskPage";
import { ReportTabs } from "../desk/ReportTabs";
import { CaseStudyList } from "./CaseStudyList";
import { CaseStudyPage } from "./CaseStudyPage";

/** `#/stewardiq/reports/case-studies[/<company_id>/<issue_id>]` (spec engagement-desk, slice 7). */
export function CaseStudiesPage({ companyId, issueId }: { companyId?: string; issueId?: string }) {
  return (
    <Frame title="Reports">
      <ReportTabs current="case-studies" />
      {companyId && issueId ? <CaseStudyPage key={`${companyId}/${issueId}`} companyId={companyId} issueId={issueId} /> : <CaseStudyList />}
    </Frame>
  );
}
