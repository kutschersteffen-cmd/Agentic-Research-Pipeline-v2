import { useMe } from "../../../lib/reviewer";
import { Frame, Waiting } from "./DeskPage";
import { useEngagement, useEngagements } from "./engagementApi";
import { EngagementList } from "./EngagementList";
import { EngagementPage } from "./EngagementPage";
import { EngagementTabs } from "./EngagementTabs";
import { NewEngagement } from "./NewEngagement";
import { Prepare } from "./Prepare";
import type { State } from "./engagements";

/** `#/engagements` and `#/engagements/closed` (spec engagement-desk, slice 2). */
export function EngagementsPage({ state }: { state: State }) {
  const list = useEngagements(state);
  return (
    <Frame title="Engagements">
      <EngagementTabs current={state} />
      <Waiting query={list} />
      {list.data && <EngagementList key={state} state={state} rows={list.data} />}
    </Frame>
  );
}

export function NewEngagementPage({ search }: { search: string }) {
  return <Frame title="Engagements"><NewEngagement companyUuid={new URLSearchParams(search).get("company")} /></Frame>;
}

/** `#/engagements/<id>[/prepare]`. */
export function OneEngagement({ id, view }: { id: string; view?: string }) {
  const engagement = useEngagement(id);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  return (
    <Frame title={engagement.data?.company ?? "Engagement"}>
      <Waiting query={engagement} />
      {engagement.data && (view === "prepare" ? <Prepare page={engagement.data} /> : <EngagementPage page={engagement.data} mayChange={mayChange} />)}
    </Frame>
  );
}
