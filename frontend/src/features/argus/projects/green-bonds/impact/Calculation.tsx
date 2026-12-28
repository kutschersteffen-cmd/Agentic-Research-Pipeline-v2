import { LoadError } from "../../../../../components/LoadError";
import type { Project } from "../../../../../types";
import { SearchList } from "../../SearchList";
import { useSums, type BondSum } from "./impactApi";
import { listHref, type Chosen } from "./ListPicker";
import { amountText, millions, shareText } from "./words";

/** `EUR 7 m held ÷ EUR 371 m in the report × 284,273 t`, one line for each amount the report relates its figures to. */
export function SumLines({ sum }: { sum: BondSum }) {
  return sum.lines.map((line) => {
    const own = line.reference_currency === "EUR" ? "" : ` (${line.reference_currency} ${millions(line.reference_amount)})`;
    const allocated = sum.allocated_share < 1 ? ` × ${shareText(sum.allocated_share)} allocated` : "";
    const divided = line.shared_over ? `EUR ${millions(line.shared_over)} from the bonds of the report, which is more than its EUR ${millions(line.reference_eur)}${own}` : `EUR ${millions(line.reference_eur)}${own} in the report`;
    return (
      <small key={`${line.reference_currency} ${line.reference_amount}`} className="muted gbo-under">
        EUR {millions(sum.held_eur)} held ÷ {divided} × {amountText(line.stated)} t{line.financed_part && ", the financed part"}{allocated}
      </small>
    );
  });
}

/** The report pages of a sum; each opens where a person checks its figures. */
export function SumPages({ sum, project, at }: { sum: BondSum; project: Project; at: { portfolio: string; day: string } }) {
  const pages = [...new Map(sum.lines.flatMap((l) => l.pages).map((p) => [`${p.document}:${p.page}`, p.page]))];
  return pages.map(([id, page], i) => <span key={id}>{i > 0 && ", "}<a href={listHref(project, "results", at, { view: "check", page: id })}>Page {page}</a></span>);
}

/** Results → Calculation: every bond that adds to avoided CO₂, with the numbers that give its amount. */
export function Calculation({ project, chosen }: { project: Project; chosen: Chosen }) {
  const at = { portfolio: chosen.portfolio.portfolio_id, day: chosen.day };
  const { data, error } = useSums(at.portfolio, at.day);
  if (error) return <LoadError what="The calculation" error={error} />;
  if (!data) return <p className="muted loading" role="status">Loading…</p>;
  if (data.bonds.length === 0) return <p className="scr-empty">No figure counts for these holdings yet.</p>;
  return (
    <>
      <p className="gbi-since"><span className="mono">{amountText(data.total)}</span> t of avoided CO₂ a year come from <span className="mono">{data.bonds.length}</span> bonds. Each adds the part of its report that the portfolio holds.</p>
      <SearchList label="Bonds" items={data.bonds} text={(b) => b.name}>
        {(shown) => (
          <table className="plain-table gbo-table">
            <thead><tr><th scope="col">Bond</th><th scope="col" className="gbo-num">Adds, t a year</th><th scope="col">In the report</th></tr></thead>
            <tbody>
              {shown.map((b) => (
                <tr key={b.security_id}>
                  <td><a href={listHref(project, "results", at, { bond: b.security_id })}>{b.name}</a><SumLines sum={b} /></td>
                  <td className="mono gbo-num">{amountText(b.amount)}</td>
                  <td><SumPages sum={b} project={project} at={at} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SearchList>
    </>
  );
}
