import type { FileFeed } from "./api";

// The columns a file can bring, for the question "What does this column hold?" and for the names in the list of errors.

type Field = [id: string, name: string, needed?: "needed"];

const SECURITY: Field[] = [["isin", "ISIN", "needed"], ["lei", "LEI"], ["name", "Name"], ["weight", "Weight", "needed"]];
const IDENTIFIERS: Field[] = [["isin", "ISIN"], ["cusip", "CUSIP"], ["sedol", "SEDOL"], ["figi", "FIGI"], ["lei", "LEI"], ["cik", "CIK"], ["permid", "PermID"]];

export const FIELDS: Record<FileFeed, Field[]> = {
  holdings: [
    ...SECURITY, ["quantity", "Quantity"], ["price", "Price"], ["market_value", "Market value in local currency", "needed"], ["currency", "Currency", "needed"],
    ["fx_rate_to_eur", "Exchange rate to euro"], ["asset_class", "Asset class"], ["portfolio", "Portfolio"],
  ],
  index: [...SECURITY, ["shares", "Shares"], ["free_float", "Free float"], ["price", "Price"], ["currency", "Currency"], ["asset_class", "Asset class"], ["index", "Index"]],
  security_master: [["issuer_id", "Company id", "needed"], ["issuer_name", "Company name"], ...IDENTIFIERS, ["valid_from", "Valid from"], ["valid_to", "Valid to"],
    ["nace_code", "NACE code"], ["nace_rev", "NACE revision"], ["isic_code", "ISIC code"], ["gics_code", "GICS code"]],
  esg: [
    ["company_id", "Company id", "needed"], ["climate_scope1_tco2e", "Scope 1 emissions", "needed"], ["climate_scope2_tco2e", "Scope 2 emissions", "needed"],
    ["climate_scope3_tco2e", "Scope 3 emissions", "needed"], ["climate_carbon_intensity", "Carbon intensity", "needed"], ["climate_evic_eur_m", "EVIC in EUR m", "needed"],
    ["climate_revenue_eur_m", "Revenue in EUR m"], ["climate_green_revenue_pct", "Green revenue in %", "needed"],
  ],
};

export const fieldName = (feed: FileFeed, id: string) => FIELDS[feed].find(([field]) => field === id)?.[1] ?? id;
/** The needed columns that no header of the file stands for. */
export const stillNeeded = (feed: FileFeed, chosen: Record<string, string | null>) =>
  FIELDS[feed].filter(([id, , needed]) => needed && !Object.values(chosen).includes(id)).map(([, name]) => name);
