import "../../../styles/argusScreens.css";
import "../../../styles/stewardMeridian.css";
import "../../../styles/engagements.css";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { ScreenHead as ArgusScreenHead } from "../../../components/argus/ScreenHead";
import type { EngagementRecord } from "../../../types";
import { errorDetail } from "../proxybeacon/votes";
import { openIssues } from "../../../lib/engagements";
import { engagementKeys } from "./api";
import { Objectives } from "./Objectives";
import { Universes } from "./Universes";

/** `#/engagements` (objectives and dialogues) and `#/engagements/universes` (thematic universes) (spec stewardiq-stewardos, slice 7). */
export function Engagements({ sub }: { sub: string | undefined }) {
  const tab = sub === "universes" ? "universes" : "objectives";
  const records = useQuery({ queryKey: engagementKeys.records, queryFn: async () => ((await api.listEngagementRecords()) as { records: EngagementRecord[] }).records });
  const programmes = useQuery({ queryKey: engagementKeys.programmes, queryFn: async () => (await api.listProgrammes()).programmes });
  const tabs = [
    { id: "objectives", label: "Objectives and dialogues", href: "#/engagements", count: records.data ? openIssues(records.data).length : null },
    { id: "universes", label: "Thematic universes", href: "#/engagements/universes", count: programmes.data?.length ?? null },
  ];
  const failed = tab === "objectives" ? records : programmes;
  return (
    <section className="page scr scr-page eng-page st-meridian">
      <ArgusScreenHead screen="StewardIQ" crumbs="Engagements">
        <a className="st-ghost" href="#/proxybeacon/analytics">ProxyDesk</a>
      </ArgusScreenHead>
      <nav className="eng-tabs st-seg" aria-label="Engagements">
        {tabs.map((t) => (
          <a key={t.id} href={t.href} aria-current={t.id === tab ? "page" : undefined}>{t.label}{t.count !== null && <span>{t.count}</span>}</a>
        ))}
      </nav>
      {failed.isError && <p className="error-text" role="alert">{errorDetail(failed.error)}</p>}
      {failed.isPending && <p className="muted" role="status">Loading…</p>}
      {tab === "objectives" && records.data && <Objectives records={records.data} />}
      {tab === "universes" && programmes.data && <Universes programmes={programmes.data} />}
    </section>
  );
}
