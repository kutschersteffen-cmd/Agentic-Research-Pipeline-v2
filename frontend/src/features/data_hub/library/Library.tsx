import { AddPage } from "./AddPage";
import { DocumentPage } from "./DocumentPage";
import { LibraryPage } from "./LibraryPage";
import { ValuePage } from "./ValuePage";

/** `#/library` and the pages below it: `document/<id>`, `value/<fact id>`, `add`. */
export function Library({ params }: { params: string[] }) {
  const [page, id] = params;
  if (page === "document" && id) return <DocumentPage key={id} docId={id} />;
  if (page === "value" && /^\d+$/.test(id ?? "")) return <ValuePage key={id} factId={Number(id)} />;
  return page === "add" ? <AddPage /> : <LibraryPage />;
}
