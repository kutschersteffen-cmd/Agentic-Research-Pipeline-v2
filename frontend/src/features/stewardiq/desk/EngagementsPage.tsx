import { useMe } from "../../../lib/reviewer";
import { Frame, Waiting } from "./DeskPage";
import { useEngagement, useEngagements } from "./engagementApi";
import { EngagementList } from "./EngagementList";
import { EngagementPage } from "./EngagementPage";
import { EngagementTabs } from "./EngagementTabs";
import { NewEngagement } from "./NewEngagement";
import { OneLetter } from "./OneLetter";
import { Prepare } from "./Prepare";
import type { OnePage, State } from "./engagements";

/** `#/engagements` and `#/engagements/closed` (spec engagement-desk, slice 2). */
export function EngagementsPage({ state }: { state: State }) {
  const list = useEngagements(state);
  return (
    <Frame title="Engagements">
      <EngagementTabs current={state} />
      <Waiting query={list} what="The engagements" />
      {list.data && <EngagementList key={state} state={state} rows={list.data} />}
    </Frame>
  );
}

export function NewEngagementPage({ search }: { search: string }) {
  const asked = new URLSearchParams(search);
  return <Frame title="Engagements"><NewEngagement companyUuid={asked.get("company")} theme={asked.get("theme")} /></Frame>;
}

function View({ page, view, mayChange }: { page: OnePage; view?: string; mayChange: boolean }) {
  if (view === "prepare") return <Prepare page={page} />;
  if (view === "letter") return <OneLetter page={page} mayChange={mayChange} />;
  return <EngagementPage page={page} mayChange={mayChange} />;
}

/** `#/engagements/<id>[/prepare|/letter]`. */
export function OneEngagement({ id, view }: { id: string; view?: string }) {
  const engagement = useEngagement(id);
  const mayChange = useMe()?.role !== "viewer"; // the server decides; until it answers nothing is hidden
  return (
    <Frame title={engagement.data?.company ?? "Engagement"}>
      <Waiting query={engagement} what="The engagement" />
      {engagement.data && <View page={engagement.data} view={view} mayChange={mayChange} />}
    </Frame>
  );
}
