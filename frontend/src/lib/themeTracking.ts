/** Words for the theme tracking pages (spec theme-tracking, slice 4). */

/** A company's role (`no role` while none was assigned), then `also in company search` when it is in a company search. */
export const roleText = (role: string | null, inCompanySearch: boolean): string =>
  `${role ?? "no role"}${inCompanySearch ? " · also in company search" : ""}`;

/** A share (a fraction) as a percent with one decimal. */
export const sharePercent = (share: number): string => `${(share * 100).toFixed(1)}%`;
