import { useState } from "react";
import { api } from "../../api/client";
import { askErrorText } from "../../lib/askError";
import { useMe } from "../../lib/reviewer";
import type { AgentTurn } from "../../types";
import { RichText } from "../TurnCard";
import { WorkButton } from "../WorkButton";

type Asked = { question: string; turn: AgentTurn | null; error: string | null };

/** ARP looks into the part on screen, and answers here, under the question. The chat it makes is in Agent ARP as well; nothing is decided. */
export function AskHere({ about }: { about: string }) {
  const me = useMe();
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<Asked[]>([]);
  if (!me || me.role === "viewer") return null;
  const thread = asked.findLast((a) => a.turn)?.turn?.thread_id;
  const settle = (how: Partial<Asked>) => setAsked((all) => all.map((a, i) => (i === all.length - 1 ? { ...a, ...how } : a)));
  async function ask() {
    const question = text.trim();
    if (!question) return;
    setText("");
    setAsked((all) => [...all, { question, turn: null, error: null }]);
    try {
      settle({ turn: await api.postAgentTurn({ question: thread ? question : `About ${about}: ${question}`, context: { workspace: "home" }, thread_id: thread }) });
    } catch (e) {
      settle({ error: askErrorText(e) });
      setText(question);
    }
  }
  return (
    <section className="ibx-ask">
      <h4>Ask ARP about this</h4>
      {asked.map((a, i) => (
        <div key={i}>
          <p className="ibx-asked">{a.question}</p>
          {a.error ? <p className="rv-error" role="alert">{a.error}</p>
            : !a.turn ? <p className="loading" role="status">ARP is working.</p>
              : <>{a.turn.status === "failed" ? <p className="rv-error" role="alert">{a.turn.error}</p> : a.turn.status === "running" ? <p>ARP is still working on it. The answer comes in the chat.</p> : a.turn.narrative ? <RichText text={a.turn.narrative} /> : <p>The answer is in the chat.</p>}<a className="ibx-link" href={`#/agent/chat/${encodeURIComponent(a.turn.thread_id)}`}>Open the chat</a></>}
        </div>
      ))}
      <form className="ibx-ask-line" onSubmit={(e) => e.preventDefault()}>
        <input aria-label="Your question about this" placeholder="What should ARP check?" value={text} onChange={(e) => setText(e.target.value)} />
        <WorkButton type="submit" className="ibx-ghost" disabled={!text.trim()} onClick={ask}>Ask</WorkButton>
      </form>
    </section>
  );
}
