export const COMPANY_TABS = [["overview", "Overview"], ["ledger", "Ledger"], ["filings", "Filings"], ["transition", "Transition"], ["stewardship", "Stewardship"]] as const;
export type CompanyTab = (typeof COMPANY_TABS)[number][0];

/** The company page's tab named by the address; an unknown or missing one is the overview. */
export const companyTabOf = (v: string | undefined): CompanyTab => COMPANY_TABS.find(([id]) => id === v)?.[0] ?? "overview";
