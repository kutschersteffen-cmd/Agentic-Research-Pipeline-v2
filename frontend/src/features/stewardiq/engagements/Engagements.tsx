import "../../../styles/engagements.css";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { ScreenHead } from "../../../components/ScreenHead";
import { WorkspaceDrawing } from "../../../components/WorkspaceDrawing";
import type { EngagementRecord } from "../../../types";
import { errorDetail } from "../proxybeacon/votes";
import { openIssues } from "../../../lib/engagements";
import { engagementKeys } from "./api";
import { Objectives } from "./Objectives";
import { Universes } from "./Universes";

/** `#/engagements` (objectives and dialogues) and `#/engagements/universes` (thematic universes) (spec stewardiq-stewardos, slice 7). */
export function Engagements({ sub, search = "" }: { sub: string | undefined; search?: string }) {
  const company = new URLSearchParams(search).get("company");
  const issue = new URLSearchParams(search).get("issue");
  const tab = sub === "universes" ? "universes" : "objectives";
  const records = useQuery({ queryKey: engagementKeys.records, queryFn: async () => ((await api.listEngagementRecords()) as { records: EngagementRecord[] }).records });
  const programmes = useQuery({ queryKey: engagementKeys.programmes, queryFn: async () => (await api.listProgrammes()).programmes });
  const tabs = [
    { id: "objectives", label: "Objectives and dialogues", href: "#/engagements", count: records.data ? openIssues(records.data).length : null },
    { id: "universes", label: "Thematic universes", href: "#/engagements/universes", count: programmes.data?.length ?? null },
  ];
  const failed = tab === "objectives" ? records : programmes;
  return (
    <div className="page scr-page eng-page">
      <ScreenHead
        workspace={["StewardIQ", "#/stewardiq"]}
        crumbs={[["Engagements"]]}
        title="Engagements"
        lead="Dialogues and objectives on every engaged company, who to engage next, and the thematic universes engagement starts from."
        icon={<span className="scr-drawing"><WorkspaceDrawing id="stewardiq" accent={null} known fit /></span>}
      />
      <nav className="eng-tabs" aria-label="Engagements">
        {tabs.map((t) => (
          <a key={t.id} href={t.href} aria-current={t.id === tab ? "page" : undefined}>{t.label}{t.count !== null && <span>{t.count}</span>}</a>
        ))}
      </nav>
      {failed.isError && <p className="error-text" role="alert">{errorDetail(failed.error)}</p>}
      {failed.isPending && <p className="muted" role="status">Loading…</p>}
      {tab === "objectives" && records.data && <>
        {company && <p>Company {company} {issue && <>· Engagement {issue}</>} · <a href="#/engagements">Show all</a></p>}
        <Objectives records={company ? records.data.filter(r => r.company_id === company) : records.data} />
      </>}
      {tab === "universes" && programmes.data && <Universes programmes={programmes.data} initial={new URLSearchParams(search).get("programme")} />}
    </div>
  );
}
