import "./letters.css";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMe } from "../../../lib/reviewer";
import { useListSearch } from "../../../lib/useListSearch";
import type { S } from "../../../types";
import { CampaignPage } from "./CampaignPage";
import { Choice } from "./Choice";
import { DeskForm, Field } from "./DeskForm";
import { Frame, Waiting } from "./DeskPage";
import { yearOf } from "./engagementList";
import { EngagementTabs } from "./EngagementTabs";
import { EmptyCard } from "../../../components/EmptyCard";
import { CAMPAIGN_STATES, campaignPath, LETTERS, REASONS, type Kind } from "./letters";
import { newCampaign, useAllDrafts, useCampaign, useCampaigns, useNewCampaign } from "./lettersApi";
import { Fold } from "../../../components/workbench/Fold";

const NOTES: Record<Kind, string> = {
  votes: "Each letter names the item, our exact reason and what we expect.",
  themes: "Each letter names what falls short at the company, with the source, and what we ask for.",
};
const FIRST_YEAR = 2020;

function NewLetters() {
  const thisYear = yearOf(null);
  const [kind, setKind] = useState<Kind>("themes");
  const [votesYear, setVotesYear] = useState(thisYear);
  const [typed, setName] = useState<string | null>(null);
  const navigate = useNavigate();
  const start = useNewCampaign();
  const year = kind === "votes" ? votesYear : thisYear; // letters on themes go to this year's engagement list
  const plain = kind === "votes" ? `Votes against management ${year}` : `Themes ${year}`;
  const same = useCampaigns().data?.filter((c) => c.name.startsWith(plain)).length ?? 0;
  const name = typed ?? (same ? `${plain}, ${same + 1}` : plain);
  const years = Array.from({ length: thisYear - FIRST_YEAR + 1 }, (_, i) => thisYear - i);
  return (
    <DeskForm list={LETTERS} title="New letters" save="Start" pending={start.isPending} error={start.error} onCancel={() => void navigate(LETTERS.slice(1))}
      onSave={() => start.mutate(() => newCampaign({ name, kind, year }), { onSuccess: ({ id }) => void navigate(campaignPath(id).slice(1)) })}>
      <Choice label="Reason for writing" options={REASONS} notes={NOTES} value={kind} onChange={setKind} />
      {kind === "votes" && <Field label="Shareholder meetings in"><select value={votesYear} onChange={(e) => setVotesYear(Number(e.target.value))}>{years.map((y) => <option key={y}>{y}</option>)}</select></Field>}
      <Field label="Name"><input required value={name} onChange={(e) => setName(e.target.value)} /></Field>
    </DeskForm>
  );
}

type Row = S["CampaignRow"];

function LettersTable({ rows, mayChange }: { rows: Row[]; mayChange: boolean }) {
  const { shown, search } = useListSearch(rows, (r) => [r.name, REASONS[r.kind], CAMPAIGN_STATES[r.state]].join(" "), "Search letters");
  if (rows.length === 0) return <EmptyCard title="No letters to many companies yet" text="Pick a list of companies. Each gets its own letter with its own reasons.">{mayChange && <a className="button-link" href={`${LETTERS}/new`}>New letters</a>}</EmptyCard>;
  return (
    <div>
      {search}
      <div className="scroll-box" tabIndex={0} role="region" aria-label="Letters">
        <table className="co-table dk-table dk-plain">
          <thead><tr><th scope="col">Name</th><th scope="col" className="dk-wide">Reason for writing</th><th scope="col" className="r dk-wide">Letters</th><th scope="col">State</th><th scope="col" className="r">Replies</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id}>
                <td className="dk-of"><a href={campaignPath(r.id)}>{r.name}</a></td>
                <td className="dk-wide">{REASONS[r.kind]}</td>
                <td className="r dk-wide">{r.letters}</td>
                <td>{CAMPAIGN_STATES[r.state]}</td>
                <td className="r">{r.state === "sent" ? `${r.answered} of ${r.letters}` : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const TYPES = ["informational", "advocacy_pressure", "other"] as const;

/** How many letters were sent, by what kind of interaction they count as. */
function SentByType() {
  const letters = useAllDrafts();
  const sent = (letters.data ?? []).filter((d) => d.status === "sent");
  return (
    <Fold title="Letters sent by interaction type" end={letters.data ? sent.length : undefined}>
      <table className="co-table dk-table dk-plain">
        <thead><tr><th scope="col">Interaction type</th><th scope="col" className="r">Sent</th></tr></thead>
        <tbody>{TYPES.map((t) => <tr key={t}><td>{t.replace(/_/g, " ")}</td><td className="r">{sent.filter((d) => d.interaction_type === t).length}</td></tr>)}</tbody>
      </table>
    </Fold>
  );
}

function AllLetters({ mayChange }: { mayChange: boolean }) {
  const campaigns = useCampaigns();
  return (
    <>
      <EngagementTabs current="letters" />
      {mayChange && campaigns.data?.length !== 0 && <div className="dk-bar pf-filters"><span className="muted">One letter per company, each with its own reasons.</span><span className="pf-end wg-actions"><a className="wg-button" href={`${LETTERS}/new`}>New letters</a></span></div>}
      <Waiting query={campaigns} />
      {campaigns.data && <LettersTable rows={campaigns.data} mayChange={mayChange} />}
      <SentByType />
    </>
  );
}

function OneCampaign({ id, mayChange }: { id: string; mayChange: boolean }) {
  const campaign = useCampaign(id);
  return campaign.data ? <CampaignPage campaign={campaign.data} mayChange={mayChange} /> : <Waiting query={campaign} />;
}

/** `#/engagements/letters[/new|/<campaign id>]` (spec engagement-desk, slice 6). */
export function LettersPage({ id }: { id?: string }) {
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  return (
    <Frame title="Engagements">
      {!id ? <AllLetters mayChange={mayChange} /> : id === "new" ? <NewLetters /> : <OneCampaign key={id} id={id} mayChange={mayChange} />}
    </Frame>
  );
}
