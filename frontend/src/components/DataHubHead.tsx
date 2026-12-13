import type { ReactNode } from "react";
import { ScreenHead, type Crumb } from "./ScreenHead";

const DATA_HUB: Crumb = ["Data Hub", "#/dataHub"];

/** The head of a Data Hub screen (spec legacy-screens-linear): `Data Hub / <title>`, or the crumbs given after `Data Hub`. */
export function DataHubHead({ title, lead, crumbs, aside }: { title: string; lead?: ReactNode; crumbs?: Crumb[]; aside?: ReactNode }) {
  return <ScreenHead workspace={DATA_HUB} crumbs={crumbs ?? [[title]]} title={title} lead={lead} aside={aside} />;
}
