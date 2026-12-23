import { useQuery } from "@tanstack/react-query";
import { statesQuery } from "./api";
import { holdingsText } from "./format";

/** The line that says which holdings a page shows and who released them. Until the releases are read it names the date alone. */
export function useHoldingsText(asOf: string | null | undefined, portfolios?: string[]): string | null {
  const states = useQuery({ ...statesQuery, enabled: !!asOf });
  return asOf ? holdingsText(states.data ?? [], asOf, portfolios) : null;
}
