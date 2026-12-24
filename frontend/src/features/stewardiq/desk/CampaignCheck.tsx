import { useState } from "react";
import { detailOf } from "../../../lib/board";
import { useListSearch } from "../../../lib/useListSearch";
import { CampaignLetter } from "./CampaignLetter";
import type { StepProps } from "./CampaignPage";
import { counts, LETTER_STATES, type Letter, type LetterChange } from "./letters";
import { AskFirst, SavedText } from "./LetterParts";
import { campaigns, useCampaignChange } from "./lettersApi";
import { Icon } from "../../../components/Icon";

const ROWS_DRAWN = 300; // the search brings up the rest

type TableProps = { letters: Letter[]; mayEdit: boolean; onOpen: (company: string) => void; onRecipient: (company: string, recipient: string) => void };

function LetterTable({ letters, mayEdit, onOpen, onRecipient }: TableProps) {
  const state = (l: Letter) => (l.left_out ? "Left out" : LETTER_STATES[l.state]);
  const { shown, search } = useListSearch(letters, (l) => [l.company, l.recipient, state(l), ...l.reasons].join(" "), "Search letters", letters.length > 10);
  return (
    <div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Letters">
        <table className="co-table dk-table dk-plain dk-letters">
          <thead><tr><th scope="col">Company</th><th scope="col" className="dk-wide">Reasons</th><th scope="col">Recipient</th><th scope="col">State</th></tr></thead>
          <tbody>
            {shown.slice(0, ROWS_DRAWN).map((l) => (
              <tr key={l.company_uuid}>
                <td className="dk-of"><button type="button" className="link-button" onClick={() => onOpen(l.company_uuid)}>{l.company}</button></td>
                <td className="dk-wide">{l.reasons.join("; ")}</td>
                <td className="dk-of"><SavedText hideLabel label={`Recipient at ${l.company}`} value={l.recipient ?? ""} readOnly={!mayEdit} onSave={(text) => onRecipient(l.company_uuid, text)} /></td>
                <td className={!l.left_out && l.state !== "ready" ? "dk-amber dk-day" : "dk-day"}>{state(l)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length > ROWS_DRAWN && <p className="muted">The first {ROWS_DRAWN} of {shown.length.toLocaleString("en")}. Search for the others.</p>}
      </div>
    </div>
  );
}

/** Step 3: what is still missing, letter by letter; a click opens the whole letter. */
export function CampaignCheck({ campaign, mayEdit, onStep }: StepProps) {
  const [openId, setOpenId] = useState<string | null>(null);
  const change = useCampaignChange(campaign.id);
  const letters = campaign.letters.filter((l) => l.ticked);
  const counted = letters.filter(counts);
  const missing = counted.filter((l) => l.state !== "ready");
  const unaddressed = counted.filter((l) => !l.recipient);
  const place = letters.findIndex((l) => l.company_uuid === openId);
  if (place >= 0) {
    const next = (by: number) => setOpenId(letters[(place + by + letters.length) % letters.length].company_uuid);
    return <CampaignLetter key={openId} campaign={campaign} letter={letters[place]} mayEdit={mayEdit} onNext={next} onBack={() => setOpenId(null)} />;
  }
  const edit = (changes: LetterChange[]) => change.mutate((version) => campaigns.letters(campaign.id, version, changes));
  return (
    <>
      <div className="dk-bar pf-filters">
        <b>{counted.length} letters, {counted.length - missing.length} ready</b>
        {mayEdit && (
          <span className="pf-end wg-actions">
            {unaddressed.length > 0 && <AskFirst button="Same recipient for the rest" label="Recipient where none is set" pending={change.isPending} onSave={(recipient) => edit(unaddressed.map((l) => ({ company_uuid: l.company_uuid, recipient })))} />}
            {missing.length > 0 && <button type="button" className="wg-button" onClick={() => edit(missing.map((l) => ({ company_uuid: l.company_uuid, left_out: true })))}>Leave out the open ones</button>}
          </span>
        )}
      </div>
      <LetterTable letters={[...letters].sort((a, b) => Number(a.state === "ready") - Number(b.state === "ready"))} mayEdit={mayEdit} onOpen={setOpenId} onRecipient={(company_uuid, recipient) => edit([{ company_uuid, recipient }])} />
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      {mayEdit && (
        <div className="dk-actions">
          {campaign.state === "draft" && <button type="button" className="btn-primary" disabled={change.isPending || missing.length > 0 || counted.length === 0} aria-busy={change.isPending}
            onClick={() => change.mutate((version) => campaigns.review(campaign.id, version), { onSuccess: () => onStep("send") })}><Icon name="Send" />Send for reading</button>}
          <button type="button" className="wg-button" onClick={() => onStep("text")}><Icon name="Back" />Back</button>
        </div>
      )}
    </>
  );
}
