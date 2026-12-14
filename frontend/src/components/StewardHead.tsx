import type { ReactNode } from "react";
import { ScreenHead, type Crumb } from "./ScreenHead";

const STEWARDIQ: Crumb = ["StewardIQ", "#/stewardiq"];

/** The head of a StewardIQ screen (spec legacy-screens-linear): `StewardIQ / <title>`, or the crumbs given after `StewardIQ`.
 * `workspace` replaces the first crumb for a screen that belongs to no workspace (Presentations & Reports: `Home`). */
export function StewardHead({ title, lead, crumbs, aside, workspace = STEWARDIQ }: { title: string; lead?: ReactNode; crumbs?: Crumb[]; aside?: ReactNode; workspace?: Crumb }) {
  return <ScreenHead workspace={workspace} crumbs={crumbs ?? [[title]]} title={title} lead={lead} aside={aside} />;
}
