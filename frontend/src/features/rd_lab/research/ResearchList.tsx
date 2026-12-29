import { Icon } from "../../../components/Icon";
import { LoadError } from "../../../components/LoadError";
import { ScreenHead } from "../../../components/ScreenHead";
import { dateText } from "../../../lib/runs";
import { ListWindow, Loading, Pill, count, useRights } from "../../../pages/theme-builder/parts";
import { useFolders } from "./api";
import { folderHref, folderState, needYou } from "./words";

export function ResearchList() {
  const { canEdit } = useRights();
  const folders = useFolders();
  const all = folders.data ?? [];
  const waiting = needYou(all);
  return (
    <div className="tb-page">
      <ScreenHead
        title="Research"
        lead={folders.data ? `${count(all.length, "question", "questions")}${waiting ? `, ${waiting} ${waiting === 1 ? "needs" : "need"} you` : ""}` : undefined}
        aside={canEdit && <a className="button-link" href="#/research/new"><Icon name="Add" />New question</a>}
      />
      {folders.isError && <LoadError what="The questions" error={folders.error} />}
      {folders.isPending && <Loading />}
      {folders.data?.length === 0 && <p className="muted">No questions yet. An agent searches studies, takes the figures of the companies and works out what an effect does to their cash flows.</p>}
      {all.length > 0 && (
        <ListWindow rows={all} name={(f) => `${f.title} ${f.question}`} find="Find a question">{(shown) => (
          <table className="tb-table" aria-label="Research questions">
            <thead><tr><th>Question</th><th className="tb-w-status">State</th><th className="tb-w-number rs-wide">Companies</th><th className="tb-w-type rs-wide">Started</th></tr></thead>
            <tbody>
              {shown.map((f) => {
                const { text, tone } = folderState(f);
                return (
                  <tr key={f.folder_id}>
                    <td><a href={folderHref(f.folder_id)}>{f.title}</a>{f.question && f.question !== f.title && <small className="rs-under rs-wide">{f.question}</small>}</td>
                    <td><Pill tone={tone}>{text}</Pill></td>
                    <td className="tb-number rs-wide">{f.companies}</td>
                    <td className="tb-nowrap rs-wide">{dateText(f.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}</ListWindow>
      )}
    </div>
  );
}
