import { OriginalPage } from "../../components/OriginalPage";
import { useState } from "react";
import { PdfPageView } from "../../components/PdfPageView";
import { ReadResult } from "../../components/TurnCard";
import { ZOOM } from "../../lib/pageZoom";
import { FigureTable } from "./AnswerFigure";
import type { Source } from "./answer";
import { Icon } from "../../components/Icon";

/** An opened source in the place of the conversation: the cited page with its passage marked, or the stored rows. The chat box stays. */
export function SourceView({ source: s, onBack }: { source: Source; onBack: () => void }) {
  const [page, setPage] = useState(s.page ?? 1);
  const [zoom, setZoom] = useState<number>(ZOOM.start);
  return (
    <article>
      <p><button type="button" className="secondary ag-btn" autoFocus onClick={onBack}><Icon name="Back" />Back to the answer</button></p>
      <p className="ag-lead">{s.detail}</p>
      {s.figure ? <FigureTable figure={s.figure} />
        : !s.rawUrl ? <div className="ag-read"><ReadResult result={{ rows: s.rows ?? [] }} csvName="source.csv" /></div>
        : /\.pdf\/raw($|#)/i.test(s.rawUrl) && s.page ? <PdfPageView rawUrl={s.rawUrl} page={page} pages={null} onPage={setPage} zoom={zoom} onZoom={setZoom} mark={page === s.page ? s.quote : undefined} />
        : <OriginalPage title={s.title} src={s.rawUrl} quote={s.quote} page={s.page} />}
    </article>
  );
}
