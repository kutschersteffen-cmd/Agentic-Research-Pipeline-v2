import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import type { S } from "../../../types";
import { companyLedger, portfolioGroups } from "./api";
import { GROUP_NAME, fromHead, type CompanyRow } from "./companyRows";

const GROUPS_KEY = ["portfolio-groups"] as const;
const MAX_HEADS = 50; // a group's members shown with their ledger head: the most the page reads at once

/** The company groups: the one named `My coverage`, and every other (`saved`). `loaded` is false until the list answered, `settled` until it answered or failed. */
export function useCompanyGroups() {
  const qc = useQueryClient();
  const groups = useQuery({ queryKey: GROUPS_KEY, queryFn: portfolioGroups, staleTime: 30_000 });
  const all = Array.isArray(groups.data) ? groups.data : [];
  const mine = all.filter((g) => g.kind === "companies");
  const coverage = mine.find((g) => g.name === GROUP_NAME) ?? null;
  const create = useMutation({
    mutationFn: () => api.createPortfolioGroup({ name: GROUP_NAME, kind: "companies", members: [] }),
    onSuccess: () => qc.invalidateQueries({ queryKey: GROUPS_KEY }),
  });
  return { loaded: groups.isSuccess, error: groups.isError ? groups.error : null, settled: groups.isSuccess || groups.isError, coverage, saved: mine.filter((g) => g !== coverage), all, create };
}

/** The rows of a group's members: one ledger head each (the same query as the company page's), at most 50. `pending` while none is there yet. */
export function useGroupRows(group: Pick<S["PortfolioGroup"], "members"> | null | undefined): { rows: CompanyRow[]; pending: boolean } {
  const ids = (group?.members ?? []).slice(0, MAX_HEADS);
  const heads = useQueries({
    queries: ids.map((id) => ({ queryKey: ["ledger", id, "profile"], queryFn: () => companyLedger(id, "profile"), staleTime: 60_000 })),
  });
  const rows = heads.flatMap((h) => (h.data ? [fromHead(h.data.head)] : []));
  return { rows, pending: rows.length === 0 && heads.some((h) => h.isPending) };
}
