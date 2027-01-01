import { useState } from "react";
import { Switch } from "../voting/Switch";
import { CampaignCheck } from "./CampaignCheck";
import { CampaignCompanies } from "./CampaignCompanies";
import { CampaignSend } from "./CampaignSend";
import { CampaignText } from "./CampaignText";
import { CAMPAIGN_STATES, LETTERS, REASONS, type Campaign } from "./letters";
import { GAP } from "../../../lib/gap";

const STEPS = { companies: "1 Companies", text: "2 Text", check: "3 Check", send: "4 Send" };
export type Step = keyof typeof STEPS;
/** What every step gets. `mayEdit` is false for a viewer and once the letters are sent. */
export type StepProps = { campaign: Campaign; mayEdit: boolean; onStep: (step: Step) => void };

/** The letters of one campaign in four steps; after the check they wait at the last one. */
export function CampaignPage({ campaign, mayChange }: { campaign: Campaign; mayChange: boolean }) {
  const [step, setStep] = useState<Step>(campaign.state === "draft" ? "companies" : "send");
  const props: StepProps = { campaign, mayEdit: mayChange && campaign.state !== "sent", onStep: setStep };
  const underWay = campaign.state === "in_review" || campaign.state === "approved";
  return (
    <>
      <p className="dk-back"><a href={LETTERS}>Letters</a></p>
      <h2 className="dk-goal">{campaign.name}</h2>
      <p className="muted dk-kind">{REASONS[campaign.kind]}{GAP}{campaign.year}{GAP}{CAMPAIGN_STATES[campaign.state]}</p>
      <div className="pf-filters dk-bar"><Switch label="Steps" options={STEPS} value={step} onChange={setStep} /></div>
      {campaign.send_back_reason && <p className="dk-lead"><b className="dk-amber">Sent back</b> {campaign.send_back_reason}</p>}
      {underWay && step !== "send" && <p className="muted">Any change brings the letters back to draft.</p>}
      {step === "companies" && <CampaignCompanies {...props} />}
      {step === "text" && <CampaignText {...props} />}
      {step === "check" && <CampaignCheck {...props} />}
      {step === "send" && <CampaignSend {...props} mayChange={mayChange} />}
    </>
  );
}
