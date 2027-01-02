import { useEffect, useRef, useState } from "react";
import { saveBlob } from "../api/client";
import { MINIAPP_SANDBOX, miniappDocument } from "../lib/miniapp";

function currentTheme(): "dark" | "light" {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

/** A Tier-3 sandboxed mini-app (script-free HTML/SVG): follows Marine Dark / Schneeweiß Light theme and
 * supports 1-click standalone HTML download plus follow-up Ask chips outside the frame. */
export function MiniAppFrame({ title, html, asks, onAsk }: { title: string; html: string; asks: string[]; onAsk: (text: string) => void }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [theme, setTheme] = useState<"dark" | "light">(currentTheme);

  useEffect(() => {
    const obs = new MutationObserver(() => setTheme(currentTheme()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);

  const srcDoc = miniappDocument(html, theme);
  const download = () => {
    const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "miniapp";
    saveBlob(new Blob([srcDoc], { type: "text/html;charset=utf-8" }), `arp-${slug}.html`);
  };

  return (
    <>
      <div className="ag-miniapp-bar">
        <button type="button" className="secondary agent-miniapp-enter" onClick={() => frame.current?.focus()}>Scroll the mini-app</button>
        <button type="button" className="secondary ag-btn" onClick={download}>Download HTML</button>
      </div>
      <iframe ref={frame} className="agent-miniapp" title={title} tabIndex={0} sandbox={MINIAPP_SANDBOX} srcDoc={srcDoc} />
      {asks.length > 0 && (
        <div className="agent-miniapp-asks" role="group" aria-label="Ask a follow-up">
          {asks.map((q, i) => <button key={i} type="button" className="secondary" onClick={() => onAsk(q)}>{q}</button>)}
        </div>
      )}
    </>
  );
}
