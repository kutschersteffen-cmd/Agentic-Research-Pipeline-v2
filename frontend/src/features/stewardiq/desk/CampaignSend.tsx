import { useNavigate } from "react-router-dom";
import { detailOf } from "../../../lib/board";
import { dayMonth } from "../../../lib/issuer360";
import { useListSearch } from "../../../lib/useListSearch";
import type { StepProps } from "./CampaignPage";
import { campaignPath, counts, REPLIES, type Campaign, type Letter } from "./letters";
import { AskFirst, Download, MarkAsSent } from "./LetterParts";
import { campaigns, downloadCampaign, remind, useCampaignChange, useLetterText, useNewCampaign } from "./lettersApi";
import { Icon } from "../../../components/Icon";

type Part = { key: string; label: string; letters: number; text: string | null; readBy: string | null };

/** `text` is null for a whole letter: its words are asked for when it is shown. */
type PartProps = { campaign: Campaign; part: Part };

/** Every text the second person reads once: the common one, each passage, and each letter changed by hand. */
function partsOf(campaign: Campaign): Part[] {
  const letters = campaign.letters.filter(counts);
  const used = (key: string) => letters.filter((l) => l.keys.includes(key)).length;
  return [
    { key: "common", label: "Same in every letter", letters: letters.length, text: campaign.common_text, readBy: campaign.common_read_by },
    ...campaign.passages.filter((p) => used(p.key) > 0 && p.text.trim()).map((p) => ({ key: p.key, label: p.label, letters: used(p.key), text: p.text, readBy: p.read_by })),
    ...letters.filter((l) => l.to_read).map((l) => ({ key: l.company_uuid, label: `Changed by hand: ${l.company}`, letters: 1, text: null, readBy: l.read_by })),
  ];
}

/** One text with its tick, which waits until the words are here. */
function ToRead({ campaign, part: p }: PartProps) {
  const change = useCampaignChange(campaign.id);
  const letter = useLetterText(campaign, p.text === null ? p.key : null);
  const text = p.text ?? (letter.isPlaceholderData ? undefined : letter.data);
  const error = letter.error ?? change.error;
  return (
    <li>
      <div>
        <h3>{p.label} <span className="muted">{p.letters} {p.letters === 1 ? "letter" : "letters"}</span></h3>
        <p className="dk-words">{text}</p>
        {error && <p className="error-text" role="alert">{detailOf(error)}</p>}
      </div>
      {p.readBy ? <span className="muted">Read by {p.readBy}</span>
        : campaign.may_approve ? <button type="button" className="wg-button" aria-label={`Mark as read: ${p.label}`} disabled={text === undefined || change.isPending} aria-busy={change.isPending} onClick={() => change.mutate((version) => campaigns.read(campaign.id, version, p.key))}>Mark as read</button>
          : <span className="muted">Not read yet</span>}
    </li>
  );
}

function Reading({ campaign, onStep }: StepProps) {
  const change = useCampaignChange(campaign.id);
  const parts = partsOf(campaign);
  const open = parts.filter((p) => !p.readBy).length;
  const mine = campaign.may_approve;
  return (
    <>
      <div className="dk-bar pf-filters">
        <b>{mine ? `${open} of ${parts.length} texts to read` : "A second person reads these texts before anything goes out."}</b>
        <span className="pf-end wg-actions"><button type="button" className="wg-button" onClick={() => onStep("check")}>Open the letters</button></span>
      </div>
      <ol className="dk-reading scroll-box" tabIndex={0} aria-label="What to read">
        {parts.map((p) => <ToRead key={p.key} campaign={campaign} part={p} />)}
      </ol>
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      {mine && (
        <div className="dk-actions">
          <button type="button" className="btn-primary" disabled={open > 0 || change.isPending} aria-busy={change.isPending} onClick={() => change.mutate((version) => campaigns.approve(campaign.id, version))}><Icon name="Approve" />Approve all</button>
          <AskFirst button="Send back" label="What should change" pending={change.isPending} onSave={(reason) => change.mutate(() => campaigns.sendBack(campaign.id, reason))} />
        </div>
      )}
    </>
  );
}

function ReplyTable({ campaign, mayChange }: { campaign: Campaign; mayChange: boolean }) {
  const change = useCampaignChange(campaign.id);
  const letters = campaign.letters.filter(counts);
  const { shown, search } = useListSearch(letters, (l) => [l.company, l.reply && REPLIES[l.reply], ...l.reasons].join(" "), "Search replies");
  const set = (l: Letter, reply: "waiting" | "address_not_valid") => change.mutate(() => campaigns.reply(campaign.id, { company_uuid: l.company_uuid, reply }));
  return (
    <div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Replies">
        <table className="co-table dk-table dk-plain dk-letters-replies">
          <thead><tr><th scope="col">Company</th><th scope="col" className="dk-wide">Reasons</th><th scope="col">Reply</th><th scope="col">Date</th>{mayChange && <th scope="col" aria-label="Action" />}</tr></thead>
          <tbody>
            {shown.map((l) => (
              <tr key={l.company_uuid}>
                <td className="dk-of"><a href={`#/companies/${l.company_uuid}/stewardship`}>{l.company}</a></td>
                <td className="dk-wide">{l.reasons.join("; ")}</td>
                <td className={l.reply === "address_not_valid" ? "dk-amber" : undefined}>{l.reply && REPLIES[l.reply]}</td>
                <td className="dk-day">{l.replied_on && dayMonth(l.replied_on)}</td>
                {mayChange && <td className="r">
                  {l.reply === "waiting" && <button type="button" className="link-button" aria-label={`Address not valid: ${l.company}`} disabled={change.isPending} aria-busy={change.isPending} onClick={() => set(l, "address_not_valid")}>Address not valid</button>}
                  {l.reply === "address_not_valid" && <button type="button" className="link-button" aria-label={`Address is valid: ${l.company}`} disabled={change.isPending} aria-busy={change.isPending} onClick={() => set(l, "waiting")}>Address is valid</button>}
                </td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
    </div>
  );
}

function Replies({ campaign, mayChange }: { campaign: Campaign; mayChange: boolean }) {
  const reminder = useNewCampaign();
  const navigate = useNavigate();
  const letters = campaign.letters.filter(counts);
  const of = (reply: Letter["reply"]) => letters.filter((l) => l.reply === reply).length;
  const waiting = of("waiting");
  return (
    <>
      <div className="dk-bar pf-filters">
        <b>{of("answered")} of {letters.length} answered</b><span className="muted">Sent on {dayMonth(campaign.sent_on)}</span>
        <span className="pf-end wg-actions">
          <Download many onDownload={(format, each) => downloadCampaign(campaign.id, format, each)} />
          {mayChange && waiting > 0 && <button type="button" className="wg-button" disabled={reminder.isPending} aria-busy={reminder.isPending} onClick={() => reminder.mutate(() => remind(campaign.id), { onSuccess: ({ id }) => void navigate(campaignPath(id).slice(1)) })}>Remind {waiting} still waiting</button>}
        </span>
      </div>
      {reminder.isError && <p className="error-text" role="alert">{detailOf(reminder.error)}</p>}
      <ReplyTable campaign={campaign} mayChange={mayChange} />
      <p className="muted">A letter counts as answered once an answered contact is logged on its engagement.</p>
    </>
  );
}

/** Step 4: the second person reads and approves, somebody downloads and sends the letters, then the replies come in. ARP sends none. */
export function CampaignSend({ mayChange, ...props }: StepProps & { mayChange: boolean }) {
  const { campaign, onStep } = props;
  const change = useCampaignChange(campaign.id);
  const n = campaign.letters.filter(counts).length;
  if (campaign.state === "sent") return <Replies campaign={campaign} mayChange={mayChange} />;
  if (campaign.state === "in_review") return <Reading {...props} />;
  const approved = campaign.state === "approved";
  return (
    <div className="dk-engagement">
      <section>
        <p>{approved ? <><b>{n} {n === 1 ? "letter is" : "letters are"} approved.</b> Download them, send them, then mark them here.</> : "The letters are a draft. A second person reads them first."}</p>
        {n > 0 && <Download many onDownload={(format, each) => downloadCampaign(campaign.id, format, each)} />}
        {approved && mayChange && <MarkAsSent pending={change.isPending} onSent={(day) => change.mutate(() => campaigns.sent(campaign.id, day))} />}
        {!approved && <button type="button" className="wg-button" onClick={() => onStep("check")}><Icon name="Back" />Back to the check</button>}
        {change.isError && <p className="error-text" role="alert">{detailOf(change.error)}</p>}
      </section>
    </div>
  );
}
