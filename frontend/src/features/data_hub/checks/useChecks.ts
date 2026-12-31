import { useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useDenied } from "../hub/useOverview";
import { checksQuery } from "./api";

/** The six rules and their last result; `denied` for a person without holdings access, who gets no request that would be refused. A check that
 * ends makes every list of a rule read again. */
export function useChecks() {
  const denied = useDenied();
  const query = useQuery({ ...checksQuery, enabled: !denied });
  const cache = useQueryClient();
  const was = useRef(false);
  const running = !!query.data?.checking;
  useEffect(() => {
    if (was.current && !running) void cache.invalidateQueries({ queryKey: [...checksQuery.queryKey, "rule"] });
    was.current = running;
  }, [running, cache]);
  return { denied, query };
}
