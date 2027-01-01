import { GAP } from "./gap.ts";
/** Words for the theme tracking pages (spec theme-tracking, slice 4). */

/** A company's role (`no role` while none was assigned), then `also in company search` when it is in a company search. */
export const roleText = (role: string | null, inCompanySearch: boolean): string =>
  `${role ?? "no role"}${inCompanySearch ? `${GAP}also in company search` : ""}`;
