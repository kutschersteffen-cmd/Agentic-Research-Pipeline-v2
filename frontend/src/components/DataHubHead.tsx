import type { ReactNode } from "react";
import { ScreenHead } from "./ScreenHead";

/** The head of a Data Hub screen (spec legacy-screens-linear). */
export function DataHubHead({ title, lead, aside }: { title: string; lead?: ReactNode; aside?: ReactNode }) {
  return <ScreenHead title={title} lead={lead} aside={aside} />;
}
