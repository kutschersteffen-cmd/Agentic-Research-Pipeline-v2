import { useEffect, useLayoutEffect, useState } from "react";

/** The title of the browser tab (spec nine-medium-ux-findings, slice 5): `<page> · <workspace> · ARP`. The workspace is left out where
 * it is the page itself or the page belongs to none, and on a page of one company. While the page loads, only the workspace names it. */
export function tabTitle({ page, workspace, company, fallback }: { page: string | null; workspace: string | null; company: boolean; fallback: string }): string {
  if (!page) return `${workspace ?? fallback} · ARP`;
  return workspace && !company && page !== workspace ? `${page} · ${workspace} · ARP` : `${page} · ARP`;
}

/** The text of the first `h1` of the page, read as soon as the page `key` has drawn itself and kept up to date while it goes on drawing (null while there is none). */
export function useScreenHeading(key: string): string | null {
  const [heading, setHeading] = useState<string | null>(null);
  const read = () => setHeading(document.querySelector("#main h1, .wb-list-wrap[role=main] h1")?.textContent?.trim() || null);
  useLayoutEffect(read, [key]); // eslint-disable-line react-hooks/exhaustive-deps -- `read` only reads the document
  useEffect(() => {
    let frame = 0;
    const later = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(read); };
    const observer = new MutationObserver(later);
    observer.observe(document.getElementById("main") ?? document.body, { childList: true, subtree: true, characterData: true });
    return () => { observer.disconnect(); cancelAnimationFrame(frame); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return heading;
}
