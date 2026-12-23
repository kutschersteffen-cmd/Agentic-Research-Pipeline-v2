import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { useListSearch } from "../../../lib/useListSearch";
import type { StepProps } from "./CampaignPage";
import { campaigns, useCampaignChange } from "./lettersApi";

const ROWS_DRAWN = 300; // the search brings up the rest

/** Step 1: who gets a letter, and why. */
export function CampaignCompanies({ campaign, mayEdit, onStep }: StepProps) {
  const change = useCampaignChange(campaign.id);
  const [pressed, setPressed] = useState<Record<string, boolean>>({}); // shown at once, while the server stores it
  const ticked = (company: string, stored: boolean) => (change.isPending ? pressed[company] ?? stored : stored);
  const { shown, search } = useListSearch(campaign.letters, (l) => [l.company, ...l.reasons].join(" "), "Search companies", campaign.letters.length > 10);
  const tick = (companies: string[], on: boolean) => {
    setPressed({ ...(change.isPending ? pressed : {}), ...Object.fromEntries(companies.map((c) => [c, on])) });
    change.mutate((version) => campaigns.letters(campaign.id, version, companies.map((company_uuid) => ({ company_uuid, ticked: on }))));
  };
  const chosen = campaign.letters.filter((l) => ticked(l.company_uuid, l.ticked)).length;
  const all = (on: boolean) => tick(shown.filter((l) => l.ticked !== on).map((l) => l.company_uuid), on);
  return (
    <>
      <div className="dk-bar pf-filters">
        <b>{chosen} of {campaign.letters.length} companies get a letter</b>
        {mayEdit && <span className="pf-end wg-actions"><button type="button" className="wg-button" onClick={() => all(true)}>Choose all</button><button type="button" className="wg-button" onClick={() => all(false)}>Choose none</button></span>}
      </div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Companies">
        <table className="co-table dk-table dk-plain dk-letters">
          <thead><tr><th scope="col">Company</th><th scope="col">{campaign.kind === "votes" ? "Our reasons" : "Themes"}</th></tr></thead>
          <tbody>
            {shown.slice(0, ROWS_DRAWN).map((l) => (
              <tr key={l.company_uuid}>
                <td className="dk-of"><label className="dk-tick"><input type="checkbox" disabled={!mayEdit} checked={ticked(l.company_uuid, l.ticked)} onChange={(e) => tick([l.company_uuid], e.target.checked)} />{l.company}</label></td>
                <td className="dk-of">{l.reasons.join("; ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length > ROWS_DRAWN && <p className="muted">The first {ROWS_DRAWN} of {shown.length.toLocaleString("en")}. Search for the others.</p>}
      </div>
      {campaign.kind === "themes" && <p className="muted">Companies we already had contact with this year are not chosen at first.</p>}
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      <div className="dk-actions"><button type="button" className="btn-primary" disabled={chosen === 0} onClick={() => onStep("text")}>Next: text</button></div>
    </>
  );
}
