/** The views of a portfolio, in the order of the view bar; the id is the last part of the address. */
export const VIEWS = [
  { id: "overview", label: "Overview" },
  { id: "holdings", label: "Holdings" },
  { id: "allocation", label: "Sectors & regions" },
  { id: "esg", label: "ESG" },
  { id: "emissions", label: "Financed emissions" },
  { id: "exclusions", label: "Exclusions" },
  { id: "engagement", label: "Engagement & alerts" },
] as const;
