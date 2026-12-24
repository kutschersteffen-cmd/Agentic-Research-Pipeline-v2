import { detailOf } from "../../../lib/board";
import type { StepProps } from "./CampaignPage";
import { counts } from "./letters";
import { PaperOf, SavedText } from "./LetterParts";
import { campaigns, useCampaignChange } from "./lettersApi";
import { Icon } from "../../../components/Icon";

/** Step 2: what is the same in every letter and one passage per reason or theme, beside one letter as an example. */
export function CampaignText({ campaign, mayEdit, onStep }: StepProps) {
  const change = useCampaignChange(campaign.id);
  const letters = campaign.letters.filter(counts);
  const used = (key: string) => letters.filter((l) => l.keys.includes(key)).length;
  const example = letters.find((l) => l.findings.length > 0) ?? letters[0];
  return (
    <>
      <div className="dk-letter">
        <div className="dk-engagement">
          <section>
            <h2>Same in every letter</h2>
            <SavedText hideLabel label="Same in every letter" rows={7} value={campaign.common_text} readOnly={!mayEdit} onSave={(common_text) => change.mutate((version) => campaigns.edit(campaign.id, { version, common_text }))} />
            <p className="muted">Filled in for each letter: {"{company}"}, {"{held}"} the value we hold, {"{count}"} the number of points, {"{lead}"}.</p>
          </section>
          {campaign.passages.filter((p) => used(p.key) > 0).map((p) => (
            <section key={p.key}>
              <h2>{p.label} <span className="muted">in {used(p.key)} {used(p.key) === 1 ? "letter" : "letters"}</span></h2>
              <SavedText hideLabel label={p.label} rows={3} value={p.text} placeholder="No text yet" readOnly={!mayEdit} onSave={(text) => change.mutate((version) => campaigns.edit(campaign.id, { version, passages: [{ key: p.key, text }] }))} />
            </section>
          ))}
          <p className="muted">Below each passage every letter lists what falls short at its company, with the source and our request.</p>
          {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
        </div>
        {example && <div><p className="muted dk-example">Example</p><PaperOf campaign={campaign} letter={example} /></div>}
      </div>
      <div className="dk-actions"><button type="button" className="btn-primary" onClick={() => onStep("check")}>Next: check</button><button type="button" className="wg-button" onClick={() => onStep("companies")}><Icon name="Back" />Back</button></div>
    </>
  );
}
