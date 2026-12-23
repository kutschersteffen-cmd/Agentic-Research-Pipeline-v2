import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { LEGAL_FIRST, type Campaign, type FindingChange, type Letter, type LetterChange } from "./letters";
import { Paper, SavedText } from "./LetterParts";
import { campaigns, useCampaignChange } from "./lettersApi";
import { RecordCheck } from "./RecordCheck";

type FindingProps = { finding: Letter["findings"][number]; mayEdit: boolean; onEdit: (change: Omit<FindingChange, "key">) => void };

/** One thing that falls short, or one vote against; a change holds for this letter alone. */
function Finding({ finding: f, mayEdit, onEdit }: FindingProps) {
  return (
    <li>
      <p>{f.expectation}{f.source && <small>{f.source}</small>}</p>
      {!f.left_out && (
        <>
          <SavedText label="What we found" rows={2} value={f.found ?? ""} readOnly={!mayEdit} onSave={(found) => onEdit({ found })} />
          <SavedText label="What we ask for" rows={2} value={f.request ?? ""} readOnly={!mayEdit} onSave={(request) => onEdit({ request })} />
        </>
      )}
      {mayEdit && (
        <span className="dk-links">
          <button type="button" className="link-button" onClick={() => onEdit({ left_out: !f.left_out })}>{f.left_out ? "Put back in" : "Leave out of this letter"}</button>
          {f.changed && <button type="button" className="link-button" onClick={() => onEdit({ found: null, request: null })}>Back to the record</button>}
        </span>
      )}
    </li>
  );
}

type Props = { campaign: Campaign; letter: Letter; mayEdit: boolean; onNext: (by: 1 | -1) => void; onBack: () => void };

/** One letter of many: the whole text, and beside it what belongs to this company alone. */
export function CampaignLetter({ campaign, letter: l, mayEdit, onNext, onBack }: Props) {
  const change = useCampaignChange(campaign.id);
  const legal = useCampaignChange(campaign.id);
  const edit = (what: Omit<LetterChange, "company_uuid">) => change.mutate((version) => campaigns.letters(campaign.id, version, [{ company_uuid: l.company_uuid, ...what }]));
  return (
    <>
      <div className="dk-bar dk-letter-bar pf-filters">
        <button type="button" className="link-button" onClick={onBack}>All letters</button>
        <span className="pf-end wg-actions">
          {mayEdit && <button type="button" className="wg-button" onClick={() => edit({ left_out: !l.left_out })}>{l.left_out ? "Put back in" : "Leave out"}</button>}
          <button type="button" className="wg-button" onClick={() => onNext(-1)}>Previous</button>
          <button type="button" className="wg-button" onClick={() => onNext(1)}>Next</button>
        </span>
      </div>
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      <div className="dk-letter">
        <Paper company={l.company} recipient={l.recipient} subject={campaign.subject} text={l.text} />
        <div className="dk-engagement">
          <section className="dk-only">
            <h2>Only in this letter</h2>
            {l.left_out && <p className="muted">This company gets no letter.</p>}
            <SavedText label="Recipient" value={l.recipient ?? ""} placeholder="Chair of the board" readOnly={!mayEdit} onSave={(recipient) => edit({ recipient })} />
            <SavedText label="In our own words" rows={3} value={l.own_text ?? ""} placeholder="Optional" readOnly={!mayEdit} onSave={(own_text) => edit({ own_text })} />
          </section>
          {l.needs_legal && (
            <section>
              <h2>Legal</h2>
              {l.legal_check
                ? <p>Checked by {l.legal_check.checked_by} on {dayMonth(l.legal_check.checked_on)}. <span className="muted">{l.legal_check.note}</span></p>
                : <p><b className="dk-amber">{LEGAL_FIRST}</b></p>}
              {!l.legal_check && mayEdit && <RecordCheck onSave={(check) => legal.mutate((version) => campaigns.legalCheck(campaign.id, { version, company_uuid: l.company_uuid, ...check }))} pending={legal.isPending} error={legal.error} />}
            </section>
          )}
          <section>
            <h2>{campaign.kind === "votes" ? "Our votes against" : "What falls short"}</h2>
            {l.findings.length === 0 ? <p className="muted">The record has nothing for this company. Write a few words of your own.</p>
              : <ul className="dk-findings">{l.findings.map((f) => <Finding key={f.key} finding={f} mayEdit={mayEdit} onEdit={(what) => edit({ findings: [{ key: f.key, ...what }] })} />)}</ul>}
          </section>
        </div>
      </div>
    </>
  );
}
