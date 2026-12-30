import { useState } from "react";
import { CompanyCell } from "../../../components/ui/CompanyLogo";
import { detailOf } from "../../../lib/board";
import { useListSearch } from "../../../lib/useListSearch";
import { useListChange } from "./api";
import { engagedText, isPastYear, millions, resultText, themesText, type Listed } from "./engagementList";
import { StageDots } from "./StageDots";
import { useThemeNames } from "./standardsApi";
import { Icon } from "../../../components/Icon";

const ROWS_DRAWN = 300; // of the many held companies; search and filters bring up the rest
const SEARCH_FROM = 10; // rows; counted before the filters, so that the search field stays where it is

function Engaged({ company, year }: { company: Listed; year: number }) {
  return <span className="dk-engaged" data-state={company.state}><i className="st-mark" data-filled={company.state === "engaged" || undefined} />{engagedText(company, year)}</span>;
}

/** A past year asks why a company was not engaged; that is the one thing a person can still add to it. */
function WhyNot({ year, company: c, mayChange }: { year: number; company: Listed; mayChange: boolean }) {
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState(!c.not_engaged_reason);
  const save = useListChange(year);
  if (c.not_engaged_reason && !editing) {
    return (
      <span className="dk-reason">
        {c.not_engaged_reason}
        {mayChange && <button type="button" className="link-button" aria-label={`Change the reason for ${c.name}`} onClick={() => { setReason(c.not_engaged_reason!); setEditing(true); }}>Change</button>}
      </span>
    );
  }
  return (
    <form className="dk-reason" onSubmit={(e) => { e.preventDefault(); save.mutate({ kind: "not-engaged", company: c.company_uuid, reason }, { onSuccess: () => setEditing(false) }); }}>
      {!c.not_engaged_reason && <span className="dk-amber">Reason missing</span>}
      {mayChange && <input aria-label={`Why ${c.name} was not engaged`} value={reason} onChange={(e) => setReason(e.target.value)} />}
      {mayChange && <button type="submit" className="wg-button" disabled={!reason.trim() || save.isPending}><Icon name="Save" />Save</button>}
      {c.not_engaged_reason && <button type="button" className="link-button" onClick={() => setEditing(false)}>Cancel</button>}
      {save.isError && <span className="error-text" role="alert">{detailOf(save.error)}</span>}
    </form>
  );
}

type Props = {
  year: number; companies: Listed[]; total: number; openId: string | null; mayChange: boolean; seesHoldings: boolean;
  onOpen: (id: string) => void;
};

/** The companies of a year. Beside an open profile only the columns that tell them apart stay. */
export function CompanyTable({ year, companies, total, openId, mayChange, seesHoldings, onOpen }: Props) {
  const names = useThemeNames();
  const searched = (c: Listed) => [c.name, c.isin, c.lei, themesText(c, names), c.lead, c.sector, c.region].join(" ");
  const { shown, search } = useListSearch(companies, searched, "Search companies", total > SEARCH_FROM);
  const past = isPastYear(year);
  const wide = !past && !openId;
  return (
    <div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Companies">
        <table className="co-table dk-table">
          <thead>
            <tr>
              <th scope="col">Company</th>
              {wide && <th scope="col" className="dk-wide">ISIN</th>}
              <th scope="col">Themes</th>
              <th scope="col">Engaged in {year}</th>
              {past && <th scope="col">Result at year end</th>}
              {wide && <><th scope="col" className="r dk-wide">In {year - 1}</th><th scope="col" className="r dk-wide">In {year - 2}</th><th scope="col" className="dk-wide">Stage</th></>}
              {!past && seesHoldings && <th scope="col" className="r">Held, €m</th>}
              {wide && <th scope="col" className="dk-wide">Lead</th>}
            </tr>
          </thead>
          <tbody>
            {shown.slice(0, ROWS_DRAWN).map((c) => (
              <tr key={c.company_uuid} aria-selected={c.company_uuid === openId || undefined} onClick={(e) => { if (!(e.target as HTMLElement).closest("form, button")) onOpen(c.company_uuid); }}>
                <td><CompanyCell company={c.company_uuid} name={c.name}><button type="button" className="link-button" onClick={() => onOpen(c.company_uuid)}>{c.name}</button></CompanyCell></td>
                {wide && <td className="mono dk-wide">{c.isin ?? "—"}</td>}
                <td className="dk-of">{themesText(c, names) || "—"}</td>
                <td><Engaged company={c} year={year} /></td>
                {past && <td className="dk-of">{c.state === "engaged" || c.themes.length === 0 ? resultText(c) : <WhyNot year={year} company={c} mayChange={mayChange} />}</td>}
                {wide && <><td className="r dk-wide">{c.contacts[year - 1] ?? 0}</td><td className="r dk-wide">{c.contacts[year - 2] ?? 0}</td><td className="dk-wide"><StageDots stage={c.stage} /></td></>}
                {!past && seesHoldings && <td className="r dk-held">{millions(c.held_eur ?? 0)}</td>}
                {wide && <td className="dk-wide dk-who-leads">{c.lead ?? "—"}</td>}
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length > ROWS_DRAWN && <p className="muted">The first {ROWS_DRAWN} of {shown.length}. Search or filter for the others.</p>}
      </div>
    </div>
  );
}
