import { useState } from "react";
import { errorDetail } from "../../lib/barrier";
import { DESK_QUESTION_KEY, startChatWithFiles } from "../../lib/deskUploads";
import type { OverviewData } from "../../lib/argusOverview";
import { FileDropZone } from "../desk/FileDropZone";
import { OrbChat } from "./OrbChat";

/** The Argus Overview's Research Desk card: ask, drop reports, or open one of the latest chats. */
export function DeskCard({ chats }: { chats: OverviewData["recent_chats"] }) {
  const [sending, setSending] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const ask = async (question: string) => {
    sessionStorage.setItem(DESK_QUESTION_KEY, question);
    window.location.hash = "#/argus/desk";
    return true;
  };
  const drop = async (files: File[]) => {
    setSending(files.length);
    try {
      await startChatWithFiles(files);
    } catch (err) {
      setError(`The chat could not be started: ${errorDetail(err as Error)}`);
    }
    setSending(0);
  };

  return (
    <section className="ov-desk" aria-label="Research Desk">
      <h2>Research Desk</h2>
      <p>Ask your reports, or drop new ones.</p>
      <OrbChat context="Research Desk" phase="READY" placeholder="Ask Research Desk" ready onAction={ask} />
      {error && <p className="error-text" role="alert">{error}</p>}
      <FileDropZone compact onFiles={drop} uploading={sending} />
      {chats.length > 0 && (
        <div className="ov-desk-recent">
          <h3>Recent</h3>
          <ul>
            {chats.slice(0, 3).map((c) => <li key={c.chat_id}><a href={`#/argus/desk/${c.chat_id}`}>{c.title}</a></li>)}
          </ul>
          <a href="#/argus/desk">All chats</a>
        </div>
      )}
    </section>
  );
}
