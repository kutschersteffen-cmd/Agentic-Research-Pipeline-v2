import { useQuery } from "@tanstack/react-query";
import { overviewQuery, stateQuery, type HubState } from "./api";

/** The state an address names with `?state=`; without one the state that waits, else the one that collects. */
export function useShownState(id: string | null) {
  const overview = useQuery({ ...overviewQuery, enabled: id === null });
  const named = useQuery({ ...stateQuery(id ?? ""), enabled: id !== null });
  const state: HubState | null | undefined = id === null ? overview.data && (overview.data.waiting ?? overview.data.new) : named.data;
  return { state, read: id === null ? overview : named };
}
