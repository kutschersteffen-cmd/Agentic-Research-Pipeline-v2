import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { errorDetail } from "../lib/themeLayers";
import { webSourceUrl } from "../lib/themeBuilder";
import { roleText, sharePercent } from "../lib/themeTracking";
import type { S } from "../types";

/** The matched texts: title linked to its url (only an http(s) one; crawled), the keyword that matched, and the snippet. */
export function ThemeEvidenceList({ evidence }: { evidence: S["ThemeEvidence"][] }) {
  return (
    <ul className="plain-list">
      {evidence.map((e) => {
        const href = webSourceUrl({ source_url: e.url });
        return (
          <li key={e.content_hash}>
            {href ? <a href={href} target="_blank" rel="noreferrer">{e.title}</a> : e.title} <span className="muted">{e.keyword} · {e.snippet}</span>
          </li>
        );
      })}
    </ul>
  );
}

function CompanyLine({ c }: { c: S["TrackedCompany"] }) {
  return (
    <li>
      {c.company_uuid ? <a href={`#/companies/${encodeURIComponent(c.company_uuid)}`}>{c.name}</a> : c.name}{" "}
      <span className="muted">{roleText(c.role, c.in_company_search)}</span>
    </li>
  );
}

/** What sits under an expanded catalog row: the theme's activities, companies and evidence. */
export function TrackedThemeDetail({ candidateId }: { candidateId: string }) {
  const detail = useQuery({
    queryKey: ["theme-tracking", "theme", candidateId],
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-tracking/themes/{candidate_id}", { params: { path: { candidate_id: candidateId } } })),
  });
  if (detail.isPending) return <p className="muted loading" role="status">Loading the details…</p>;
  if (detail.isError) return <p className="error-text" role="alert">The details could not be loaded: {errorDetail(detail.error)}</p>;
  const d = detail.data;
  return (
    <div className="tracked-detail">
      <h4>Activities</h4>
      <ul className="plain-list">
        {d.activities.map((a) => <li key={a.activity_id}>{a.name} <span className="muted">{a.flag} · {sharePercent(a.share)}</span></li>)}
      </ul>
      <h4>Companies</h4>
      {d.companies.length ? <ul className="plain-list">{d.companies.map((c) => <CompanyLine key={c.company_id} c={c} />)}</ul> : <p className="muted">No companies named yet.</p>}
      <h4>Evidence · {d.period}</h4>
      <ThemeEvidenceList evidence={d.evidence} />
    </div>
  );
}
