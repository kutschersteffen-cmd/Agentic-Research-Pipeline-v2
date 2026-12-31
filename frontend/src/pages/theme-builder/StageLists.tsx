import { companiesHref } from "./address";
import { ListWindow, SidePanel } from "./parts";
import { REASON_NAMES, stageLabel, wayOf, whyOf, type Field } from "./stagesLogic";
import { refOf, type StageCompany, type ThemeState } from "./themeApi";

type Details = { onDetails: (companyId: string) => void; selected?: string };

function DetailsButton({ company, onDetails }: { company: StageCompany; onDetails: Details["onDetails"] }) {
  return <td data-do><div className="tb-actions"><button type="button" className="secondary" aria-label={`Details for ${company.name}`} onClick={() => onDetails(company.company_id)}>Details</button></div></td>;
}

const Head = ({ stage }: { stage: boolean }) => (
  <thead><tr><th>Company</th>{stage && <th>Stage</th>}<th>Why</th><th className="tb-w-actions"><span className="visually-hidden">Actions</span></th></tr></thead>
);

const Why = ({ company }: { company: StageCompany }) => (
  <td data-label="Why">{company.reason ? REASON_NAMES[company.reason] : whyOf(company)}{company.detail && <><br /><span className="muted">{company.detail}</span></>}</td>
);

const NOTE: Partial<Record<Field["stage"], string>> = {
  report: "Nobody judged these companies. Upload a report under Companies, then run them again.",
  filters: "Your filters leave these companies out. Change the filters, or bring back single companies under Companies.",
};

/** The companies that stopped at one stage, each with its reason; `held`: the ones no model read, which go to a person from there. */
export function StopList({ theme, field, held, selected, onDetails, onShowAll, search }: Details & { theme: ThemeState; field: Field; held?: boolean; onShowAll?: () => void; search: boolean }) {
  const note = held ? undefined : NOTE[field.stage];
  return (
    <section className="tb-section">
      <div className="tb-section-head"><h3>{field.name}: {held ? field.heldButton : field.button}</h3>{onShowAll && <button type="button" className="secondary" onClick={onShowAll}>Show all ratings</button>}</div>
      {note && <p>{note} <a href={companiesHref(refOf(theme))}>Go to Companies</a></p>}
      <ListWindow rows={held ? field.held : field.out} name={(c) => c.name} find="Find a company" search={search}>{(found) => (
        <table className="tb-table phone-rows" aria-label="Companies">
          <Head stage={false} />
          <tbody>
            {found.map((c) => (
              <tr key={c.company_id} aria-selected={selected === c.company_id}>
                <td className="tb-company"><strong>{c.name}</strong></td><Why company={c} /><DetailsButton company={c} onDetails={onDetails} />
              </tr>
            ))}
          </tbody>
        </table>
      )}</ListWindow>
    </section>
  );
}

/** Rows drawn at most: a few thousand rows, each with a button, take a second to draw after one letter. */
const SHOWN = 200;

/** Every company of the run that fits the words in the search field, at whatever stage it stands. */
export function FindList({ companies, text, selected, onDetails }: Details & { companies: StageCompany[]; text: string }) {
  const words = text.trim().toLowerCase();
  const all = companies.filter((c) => c.name.toLowerCase().includes(words));
  const found = all.slice(0, SHOWN);
  return (
    <div className="tb-table-wrap" data-long>
      <table className="tb-table phone-rows" aria-label="Companies of the run">
        <Head stage />
        <tbody>
          {found.map((c) => (
            <tr key={c.company_id} aria-selected={selected === c.company_id}>
              <td className="tb-company"><strong>{c.name}</strong></td><td data-label="Stage">{stageLabel(c)}</td><Why company={c} /><DetailsButton company={c} onDetails={onDetails} />
            </tr>
          ))}
        </tbody>
      </table>
      {all.length > SHOWN && <p className="muted">The first {SHOWN} of {all.length.toLocaleString("en-US")} companies. Type more of the name to narrow the list.</p>}
      {found.length === 0 && <p className="muted">Nothing found for “{text.trim()}”.</p>}
    </div>
  );
}

/** The way of a company through the stages: one line for each it passed, and where and why it stopped. */
export function Way({ company, withFilters }: { company: StageCompany; withFilters: boolean }) {
  const { steps, stop } = wayOf(company, withFilters);
  return (
    <>
      <ul className="tb-way">{steps.map((s) => <li key={s}>{s}</li>)}</ul>
      {stop && <><h3>{stop.name}</h3>{stop.detail && <p>{stop.detail}</p>}</>}
    </>
  );
}

/** The panel of a company that has no rating: its way through the stages and why it stopped. */
export function StagePanel({ company, withFilters, onClose }: { company: StageCompany; withFilters: boolean; onClose: () => void }) {
  return <SidePanel title={company.name} onClose={onClose}><Way company={company} withFilters={withFilters} /></SidePanel>;
}
