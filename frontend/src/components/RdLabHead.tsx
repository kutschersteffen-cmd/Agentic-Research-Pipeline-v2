import type { ReactNode } from "react";
import { ScreenHead } from "./ScreenHead";

/** The head of an inner Theme Lab page: its title, the purpose line under the bar and an optional actions slot on the right and, for a page below another one, the pages `above` it.
 * The page root carries `page scr-page`, which scopes the look (styles/screenLinear.css). */
export function RdLabHead({ title, purpose, actions, above }: { title: string; purpose: string; actions?: ReactNode; above?: { label: string; href: string }[] }) {
  return <ScreenHead title={title} above={above} lead={purpose} aside={actions} />;
}
