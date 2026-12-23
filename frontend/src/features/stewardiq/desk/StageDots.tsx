import { NOT_STARTED, STAGES } from "./engagementList";

/** The five steps as dots, filled up to `stage`, with its name. */
export function StageDots({ stage }: { stage: string | null }) {
  if (!stage) return <>{NOT_STARTED}</>;
  const reached = STAGES.indexOf(stage);
  return <span className="dk-stage"><span aria-hidden="true">{STAGES.map((s, i) => <i key={s} data-filled={i <= reached || undefined} />)}</span>{stage}</span>;
}
