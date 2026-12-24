import { useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { InspectorModal } from "../../../components/InspectorModal";
import { useFactTrailSource } from "../../../pages/company/useFactTrailSource";
import type { FactCitation, FactTrail } from "../../../types";
import { webUrl } from "./ledgerFormat";
import { apiMessage } from "../../../lib/apiError";

/** Opens a value's fact trail in the right panel, and a cited document of it in `viewer`, which the page renders. */
export function useFactTrail() {
  const [selected, setSelected] = useState<number | null>(null);
  const [trail, setTrail] = useState<FactTrail | null>(null);
  const [trailError, setTrailError] = useState("");
  const [document, setDocument] = useState<{ title: string; src: string } | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (selected == null) return;
    let live = true;
    setTrail(null);
    setTrailError("");
    api.getFactTrail(selected).then((t) => live && setTrail(t), (err: Error) => live && setTrailError(apiMessage(err)));
    return () => {
      live = false;
    };
  }, [selected]);

  function closeTrail() {
    setSelected(null);
    opener.current?.focus();
  }

  function openCitation(c: FactCitation) {
    setTrailError("");
    if (c.source_filename) {
      setDocument({
        title: `${c.title}${c.page != null ? ` — p. ${c.page}` : ""}`,
        src: `${api.documentRawUrl(c.company_id, c.doc_type, c.source_filename)}${c.page != null ? `#page=${c.page}` : ""}`,
      });
    } else if (webUrl(c.source_url)) {
      window.open(c.source_url ?? "", "_blank", "noopener");
    } else {
      setTrailError(`“${c.title}” has no stored file to open.`);
    }
  }

  const showTrail = useFactTrailSource(selected, trail, trailError, closeTrail, openCitation);

  function openFact(factId: number, el: HTMLElement) {
    opener.current = el;
    setSelected(factId);
    showTrail();
  }

  const viewer = document && <InspectorModal title={document.title} src={document.src} onClose={() => setDocument(null)} />;
  return { selected, trailError, setTrailError, openFact, viewer };
}
