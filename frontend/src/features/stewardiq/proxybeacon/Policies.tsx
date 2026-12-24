import { useQuery } from "@tanstack/react-query";
import { PolicyBacktest } from "./PolicyBacktest";
import { PolicyEngine } from "./PolicyEngine";
import { policiesApi, policyKeys } from "./policies";
import { LoadError } from "../../../components/LoadError";

/** `#/proxybeacon/policy`: the Voting Policy Engine; `?version=<n>` views that policy, `?view=backtest` their comparison. */
export function Policies({ version, view }: { version: number | null; view: string | null }) {
  if (view !== "backtest") return <PolicyEngine version={version} />;
  return <Backtest />;
}

function Backtest() {
  const list = useQuery({ queryKey: policyKeys.list, queryFn: policiesApi.list });
  if (list.isPending) return <p className="pd-state loading">Loading policies…</p>;
  if (list.isError) return <LoadError what="The policies" error={list.error} className="pd-state" />;
  return <PolicyBacktest policies={list.data} />;
}
