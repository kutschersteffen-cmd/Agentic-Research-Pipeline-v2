import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { errorDetail } from "../../lib/barrier";
import { ToolRow } from "./ToolRow";

const asked = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const companies = (names: string[]) => (names.length > 3 ? `${names.length} companies` : names.join(", "));

/** #/argus/desk/recent: the person's own questions, newest first; a click opens the answer. */
export function RecentQuestions() {
  const chats = useQuery({ queryKey: ["desk-chats"], queryFn: api.listDeskChats, staleTime: 0 });
  const rows = chats.data?.filter((c) => c.question);
  return (
    <>
      <ToolRow text={chats.error ? errorDetail(chats.error) : undefined} tone="act" />
      <section className="desk-body" tabIndex={0} aria-label="Recent questions">
        {rows?.length === 0 && <p className="muted">No questions yet. Your answers are kept here once you have asked something.</p>}
        {!!rows?.length && (
          <table className="desk-table desk-recent">
            <thead><tr><th>Question</th><th>Companies</th><th>Asked</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} data-opens onClick={() => { window.location.hash = `#/argus/desk/${c.id}`; }}>
                  <td><a href={`#/argus/desk/${c.id}`}>{c.question}</a></td>
                  <td><span className="desk-two">{companies(c.companies)}</span></td>
                  <td>{asked(c.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
