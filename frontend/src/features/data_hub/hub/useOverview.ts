import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { useMe } from "../../../lib/reviewer";
import { overviewQuery } from "../release/api";
import type { Overview } from "./api";

/** A person without holdings access, whom the server would refuse. */
export const useDenied = () => useMe()?.roles?.includes("holdings_reader") === false;

/** The Data Hub's state; `denied` for a person without holdings access, who gets no further request that would be refused. */
export function useOverview(): { denied: boolean; query: UseQueryResult<Overview> } {
  const denied = useDenied();
  return { denied, query: useQuery({ ...overviewQuery, enabled: !denied }) as UseQueryResult<Overview> };
}
