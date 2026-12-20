import type { ReactNode } from "react";
import { ScreenHead } from "../argus/ScreenHead";

/** The head both rating screens share: Ratings / name / version / this screen. */
export function RatingHead({ id, v, name, here, children }: { id: string; v: number; name: string | null; here: ReactNode; children?: ReactNode }) {
  return (
    <ScreenHead screen="Ratings" crumbs={<>
      <a href={`#/argus/ratings/${encodeURIComponent(id)}/v/${v}`}>{name ?? id}</a> <span className="scr-sep">/</span> v{v} <span className="scr-sep">/</span> {here}
    </>}>{children}</ScreenHead>
  );
}
