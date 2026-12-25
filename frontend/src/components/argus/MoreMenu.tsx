import type { ReactNode } from "react";
import { Popover } from "../ui/Popover";

/** The links of a page head that are not its next step, behind one button. A download leaves the box open, so a failed one can say so in its place. */
export function MoreMenu({ children }: { children: ReactNode }) {
  return <Popover label="More" align="right"><span className="wb-more">{children}</span></Popover>;
}
