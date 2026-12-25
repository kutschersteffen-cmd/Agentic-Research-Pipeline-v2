import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { LoadError } from "../../../components/LoadError";
import { Fold } from "../../../components/workbench/Fold";
import { passageLabel, passageSummary } from "../../../lib/passages";
import type { CachedDocumentDetail, DocumentPassages } from "../../../types";

type Row = { id: number; title: string | null; company_id: string | null; doc_type: string | null; filename: string | null };
const PAGE = 100;
const MAX_PAGES = 20;

/** The row of the stored text that belongs to a library document: by the company key, kind and file name of its file, else by its title. */
async function findCached(title: string, fileUrl: string | null): Promise<Row | null> {
  const [company, kind, file] = fileUrl ? fileUrl.replace(/^\/api\/documents\//, "").replace(/\/raw$/, "").split("/").map(decodeURIComponent) : [];
  for (let page = 0; page < MAX_PAGES; page++) {
    const { documents, total } = (await api.listCachedDocuments(page * PAGE, PAGE)) as { documents: Row[]; total: number };
    const found = documents.find((r) => (file ? r.company_id === company && r.doc_type === kind && r.filename === file : r.title === title));
    if (found) return found;
    if ((page + 1) * PAGE >= total) break;
  }
  return null;
}

/** How a document was cut into the passages that retrieval searches, with what looks like a bad parse. */
function PassageList({ cut, text, rawUrl }: { cut: DocumentPassages; text: string; rawUrl: string | null }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="passage-list">
      <p className="mono passage-summary">{passageSummary(cut.summary)}</p>
      <ol>
        {cut.passages.map((p) => (
          <li key={p.index}>
            <button type="button" className="passage-row" aria-expanded={open === p.index} onClick={() => setOpen(open === p.index ? null : p.index)}>
              <span className="mono">{passageLabel(p)}</span>
              {p.chars < 200 && <span className="chip">short</span>}
            </button>
            {open === p.index && (
              <>
                <pre className="passage-text">{text.slice(p.char_start, p.char_end)}</pre>
                {rawUrl && p.page_start != null && <FileLink open url={`${rawUrl}#page=${p.page_start}`} name={`page ${p.page_start}`}>Open page {p.page_start}</FileLink>}
              </>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Cut({ title, fileUrl, pdf }: { title: string; fileUrl: string | null; pdf: boolean }) {
  const read = useQuery({
    queryKey: ["library-cut", title, fileUrl],
    queryFn: async () => {
      const row = await findCached(title, fileUrl);
      if (!row) return null;
      const [cut, text] = await Promise.all([api.getCachedDocumentPassages(row.id), api.getCachedDocumentText(row.id) as Promise<CachedDocumentDetail>]);
      return { cut, text: text.full_text, row };
    },
  });
  if (read.isPending) return <p className="muted loading" role="status">Loading…</p>;
  if (read.isError) return <LoadError what="The passages" error={read.error} onRetry={() => void read.refetch()} />;
  if (!read.data) return <p className="muted">ARP keeps no stored text of this document, so there is nothing to show.</p>;
  const { cut, text, row } = read.data;
  const raw = pdf && row.company_id && row.doc_type && row.filename ? api.documentRawUrl(row.company_id, row.doc_type, row.filename) : null;
  return <PassageList cut={cut} text={text} rawUrl={raw} />;
}

/** The fold `How ARP cut the text` of a document page: its passages, read only when the fold is opened. */
export function CutText({ title, fileUrl, pdf }: { title: string; fileUrl: string | null; pdf: boolean }) {
  const [opened, setOpened] = useState(false);
  return (
    <Fold title="How ARP cut the text" summary="The passages that search reads, and what looks like a bad reading" onToggle={(o) => o && setOpened(true)}>
      {opened && <Cut title={title} fileUrl={fileUrl} pdf={pdf} />}
    </Fold>
  );
}
