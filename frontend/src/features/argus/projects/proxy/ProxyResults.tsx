import "./proxy.css";
import { useQuery } from "@tanstack/react-query";
import { projectHref } from "../../../../lib/argusProjects";
import { ArgusProjectResults } from "../../../../pages/ArgusProjectResults";
import type { Project } from "../../../../types";
import { Missing } from "../Missing";
import { SearchList } from "../SearchList";
import { PAST_HREF, PROXY, meetingHref, meetingsQuery, standText, until, type Meeting } from "./meetings";
import { ProxyMeeting } from "./ProxyMeeting";
import { StandText } from "./ProxyOverview";
import { dateText } from "../../../stewardiq/proxybeacon/votes";
import { LoadError } from "../../../../components/LoadError";

function MeetingTable({ meetings }: { meetings: Meeting[] }) {
  return (
    <SearchList label="Meetings" items={meetings} text={(m) => `${m.company} ${standText(m)}`}>
      {(shown) => (
        <table className="plain-table pxu-meetings">
          <thead>
            <tr>
              <th scope="col">Company</th><th scope="col" className="aprj-wide-only">Meeting</th><th scope="col">Cut-off</th>
              {["Items", "For", "Against", "Open"].map((h) => <th key={h} scope="col" className="pxu-num aprj-wide-only">{h}</th>)}
              <th scope="col" className="pxu-num aprj-wide-only">Differs from provider</th><th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((m) => (
              <tr key={m.meeting_id}>
                <th scope="row"><a href={meetingHref(m.meeting_id)}>{m.company}</a></th>
                <td className="mono aprj-wide-only">{m.meeting_date ? dateText(m.meeting_date) : "–"}</td>
                <td className="mono">{m.cutoff_at ? until(m) : "–"}</td>
                {[m.items, m.for, m.against, m.open].map((n, i) => <td key={i} className="mono pxu-num aprj-wide-only">{n}</td>)}
                <td className="mono pxu-num aprj-wide-only">{m.provider_received ? m.differs : "Not received"}</td>
                <td><StandText meeting={m} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </SearchList>
  );
}

/** The two or three lists of the Results tab: coming meetings, past ones, and the values of the project's own runs. */
function Lists({ shown }: { shown: "next" | "past" | "values" }) {
  const lists = [["next", "Next 90 days", projectHref(PROXY, "results")], ["past", "Last 12 months", PAST_HREF], ["values", "Values of runs", `${projectHref(PROXY, "results")}?of=runs`]];
  return <nav className="pxu-lists" aria-label="Results of">{lists.map(([key, label, href]) => <a key={key} href={href} aria-current={key === shown ? "page" : undefined}>{label}</a>)}</nav>;
}

function MeetingList({ past }: { past: boolean }) {
  const meetings = useQuery(meetingsQuery(past));
  if (meetings.isError) return <LoadError what="The meetings" error={meetings.error} />;
  if (!meetings.data) return <p className="muted loading" role="status">Loading…</p>;
  if (meetings.data.length === 0) return <p className="scr-empty">No meeting of this project's companies {past ? "in the last 12 months" : "in the next 90 days"}.</p>;
  return <MeetingTable meetings={meetings.data} />;
}

/** `#/argus/projects/proxy-usa/results[/<meeting id>[?item=<id>]]`: one row per meeting, or one meeting with its items. */
export function ProxyResults({ project, page, search }: { project: Project; page: string | undefined; search: string }) {
  const query = new URLSearchParams(search);
  if (page) return <ProxyMeeting key={page} id={page} itemId={query.get("item")} />;
  if (query.get("of") === "runs") return <div className="aprj-body"><Lists shown="values" /><ArgusProjectResults project={project} search={search} /></div>;
  const past = query.has("past");
  return <div className="aprj-body"><Lists shown={past ? "past" : "next"} />{project.universe.length === 0 ? <Missing project={project} what="This project has no companies yet." /> : <MeetingList past={past} />}</div>;
}
