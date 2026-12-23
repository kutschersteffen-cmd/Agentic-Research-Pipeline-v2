import type { ReactNode } from "react";
import { ScreenHead } from "./ScreenHead";

/** The head of an inner Theme Lab page: its title, the purpose line under the bar and an optional actions slot on the right.
 * The page root carries `page scr-page`, which scopes the look (styles/screenLinear.css). */
export function RdLabHead({ title, purpose, actions }: { title: string; purpose: string; actions?: ReactNode }) {
  return <ScreenHead title={title} lead={purpose} aside={actions} />;
}
