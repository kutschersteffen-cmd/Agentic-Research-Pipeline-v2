import type { ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { ListWindow } from "./parts";
import { RatingCells, RatingHeads, ReviewTag, isUnclear } from "./RatingCells";
import type { CompanyRating } from "./themeApi";

/** The ratings, one row per company. The page hands it the rows and what a click does and nothing else, so a graphic of the stages can
 * replace it later. `of`: the rows without a filter; `head`: the filters; `canCorrect`: which rows may be corrected or chosen. */
export function RatingsList({ rows, of, head, search = true, links = false, selected, canCorrect, onSource, onCorrect }: {
  rows: CompanyRating[]; of: number; head: ReactNode; search?: boolean; links?: boolean; selected?: CompanyRating; canCorrect: (r: CompanyRating) => boolean; onSource: (r: CompanyRating) => void; onCorrect: (r: CompanyRating) => void;
}) {
  return (
    <ListWindow rows={rows} of={of} name={(r) => r.name} find="Find a company" search={search} head={head}>{(found) => (
      <table className="tb-table tb-ratings phone-rows" aria-label="Ratings">
        <thead><tr><th>Company</th><RatingHeads reading links={links} /><th className="tb-w-review">Review</th><th className="tb-w-actions"><span className="visually-hidden">Actions</span></th></tr></thead>
        <tbody>
          {found.map((r) => (
            <tr key={r.company_id} aria-selected={selected === r}>
              <td className="tb-company"><strong>{r.name}</strong></td>
              <RatingCells of={r} reading links={links} />
              <td><ReviewTag of={r} /></td>
              <td data-do>
                <div className="tb-actions">
                  <button type="button" className="secondary" aria-label={`Source for ${r.name}`} title="Source" onClick={() => onSource(r)}><Icon name="Source" /><span className="tb-btn-word">Source</span></button>
                  {canCorrect(r) && (isUnclear(r)
                    ? <button type="button" className="secondary" aria-label={`Choose the exposure of ${r.name}`} onClick={() => onCorrect(r)}>Choose</button>
                    : <button type="button" className="secondary" aria-label={`Correct ${r.name}`} title="Correct" onClick={() => onCorrect(r)}><Icon name="Edit" /><span className="tb-btn-word">Correct</span></button>)}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    )}</ListWindow>
  );
}
