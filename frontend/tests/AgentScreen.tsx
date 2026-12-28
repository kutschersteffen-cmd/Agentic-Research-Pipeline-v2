import { useState, type MouseEvent } from "react";
import { AgentList } from "../src/features/agent/AgentList";
import { agentHref, agentSelection, type Selection } from "../src/lib/agent";
import { useAskChat } from "../src/lib/useAskChat";
import { Agent } from "../src/pages/Agent";
import { PanelHost } from "./PanelHost";

/** Agent ARP as the app shell puts it together: the left pane, the page and the side panel around one chat. Holds the address, as App does; a link of the left pane
 * changes it. */
export function AgentScreen({ initial = null, search = "", canAsk = true, pendingAsk = null }: {
  initial?: Selection; search?: string; canAsk?: boolean; pendingAsk?: { id: number; question: string } | null;
}) {
  const [at, setAt] = useState({ selected: initial, search });
  const [pending, setPending] = useState(pendingAsk);
  const hash = at.selected ? agentHref(at.selected) : "#/agent";
  const chat = useAskChat(canAsk, `${hash}${at.search}`, "Agent ARP", () => undefined);
  function follow(e: MouseEvent) {
    const href = (e.target as HTMLElement).closest('a[href^="#/agent"]')?.getAttribute("href");
    if (!href) return;
    const [path, query] = href.split("?");
    setAt({ selected: agentSelection(path.split("/").slice(2).map(decodeURIComponent)), search: query ? `?${query}` : "" });
  }
  return (
    <PanelHost>
      <p data-testid="sel">{at.selected ? `${at.selected.kind}:${at.selected.id}` : "none"}</p>
      <div onClick={follow}><AgentList hash={hash} search={at.search} chat={chat} onSearch={() => undefined} onPick={() => undefined} /></div>
      <main id="main">
        <Agent selected={at.selected} onSelect={(selected) => setAt({ selected, search: "" })} chat={chat} readOnly={!canAsk} focusToken={0} pendingAsk={pending}
          onPendingAskTaken={() => setPending(null)} search={at.search} onSearch={(q) => setAt({ selected: null, search: q })} />
      </main>
    </PanelHost>
  );
}
