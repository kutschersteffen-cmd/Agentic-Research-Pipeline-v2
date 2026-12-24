import "../../styles/argusScreens.css";
import "../../styles/stewardMeridian.css";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { typedApi, unwrap } from "../../api/typedClient";
import { queryKeys } from "../../lib/queryClient";
import { ScreenHead as ArgusScreenHead } from "../../components/argus/ScreenHead";
import { StepTabs } from "../../components/StepTabs";
import { companyRows, companySub, filterCompanies, type CompanyFilter } from "../../lib/issuer360";
import { Dossier } from "./Issuer360Dossier";
import { LoadError } from "../../components/LoadError";

const FILTERS: { id: CompanyFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "engaged", label: "Engaged" },
  { id: "not", label: "Not engaged" },
];

/** `#/issuer360` opens the first company, `#/issuer360/<company_uuid>` one dossier (spec stewardiq-stewardos, slice 6). */
export function Issuer360({ params }: { params: string[] }) {
  const cuuid = params[0];
  const [filter, setFilter] = useState<CompanyFilter>("all");
  const [q, setQ] = useState("");
  const issuers = useQuery({ queryKey: ["stewardiq", "issuers"], queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers")).issuers });
  // The votes are another feature: a failure here only leaves out the companies that have just a meeting.
  const meetings = useQuery({ queryKey: ["stewardiq", "meetings", "open"], retry: false, queryFn: () => api.listVotingMeetings({ status: "open" }) });
  const waiting = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() });

  const rows = companyRows(issuers.data ?? [], meetings.data ?? []);
  const shown = filterCompanies(rows, filter, q);
  const ready = issuers.isSuccess && !meetings.isPending;
  const engaged = (issuers.data ?? []).filter((i) => i.engagement_count > 0).length;
  const ballots = waiting.data?.ballots;

  useEffect(() => {
    if (!cuuid && ready && rows.length > 0) window.location.replace(`#/issuer360/${encodeURIComponent(rows[0].uuid)}`);
  }, [cuuid, ready, rows]);

  // The vote store groups meetings under the registry name, which can differ from the dossier row's (NUCOR CORPORATION vs Nucor Corporation).
  const registry = useQuery({ queryKey: ["company", cuuid], queryFn: () => api.getCompany(cuuid), enabled: Boolean(cuuid), staleTime: Infinity, retry: false });
  const open = registry.data?.name ?? rows.find((r) => r.uuid === cuuid)?.name;
  const analyticsHref = `#/proxybeacon/analytics?view=company${open ? `&company=${encodeURIComponent(open)}` : ""}`;
  const tiles: [string, string | number, boolean][] = [
    ["issuers", issuers.data ? rows.length : "—", false],
    ["engaged", issuers.data ? engaged : "—", false],
    ["votes to decide", ballots ?? "—", (ballots ?? 0) > 0],
  ];
  return (
    <section className="page scr scr-page i360 st-meridian">
      <ArgusScreenHead title="Issuer 360">
        <a className="st-ghost" href={analyticsHref}>Proxy Desk Company Analysis</a>
      </ArgusScreenHead>
      <div className="stat-tile-grid">
        {tiles.map(([label, value, amber]) => (
          <div key={label} className="stat-tile">
            <span className={amber ? "stat-value i360-amber" : "stat-value"}>{value}</span>
            <span className="stat-label">{label}</span>
          </div>
        ))}
      </div>
      {issuers.isError && <LoadError what="The companies" error={issuers.error} />}
      {issuers.isPending && <p className="muted loading" role="status">Loading…</p>}
      {ready && rows.length === 0 && !cuuid && <p className="muted">None yet.</p>}
      {/* A dossier in the address opens even for a company the list does not know (no engagement, no open meeting). */}
      {(rows.length > 0 || cuuid) && (
        <div className="i360-grid">
          <section aria-labelledby="i360-companies">
            <h2 id="i360-companies">Companies ({rows.length})</h2>
            <StepTabs label="Engagement" tabs={FILTERS} active={filter} onSelect={(id) => setFilter(id as CompanyFilter)} />
            <input type="search" aria-label="Search companies" placeholder="Search companies" value={q} onChange={(e) => setQ(e.target.value)} />
            <ol className="i360-list">
              {shown.map((r) => (
                <li key={r.uuid}>
                  <a href={`#/issuer360/${encodeURIComponent(r.uuid)}`} aria-current={r.uuid === cuuid ? "true" : undefined}>
                    <span><b>{r.name}</b><span>{companySub(r)}</span></span>
                    {r.engaged && <span className="i360-engaged"><i aria-hidden="true" />Engaged</span>}
                  </a>
                </li>
              ))}
              {shown.length === 0 && <li className="muted i360-none">None yet.</li>}
            </ol>
          </section>
          {cuuid && <Dossier key={cuuid} cuuid={cuuid} />}
        </div>
      )}
    </section>
  );
}
