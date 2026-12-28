import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { votingApi, votingKeys } from "./api";
import { findCompany, type Company } from "./company";
import { select, votesOf, type Selected, type Votes } from "./cube";
import { READY_MADE, type Kind, type Widget } from "./layouts";
import { namesOf, type NameOf } from "./names";

/** What the Proxy Desk shows about one company, for an answer that is about its votes. */

const KINDS: Kind[] = ["timeline", "against_by_year", "by_category", "by_year", "peers"];

/** The same widgets as on the company page of the Proxy Desk, the timeline first. */
export function recordWidgets(): Widget[] {
  const made = READY_MADE.company["Company profile"]();
  return KINDS.map((kind) => made.find((w) => w.kind === kind)!).map((w) => (w.kind === "peers" ? { ...w, size: 3 } : w));
}

export type VoteRecord = { company: Company; selected: Selected };
export type Records = { votes: Votes; names: NameOf; records: VoteRecord[] };

const LEGAL_FORM = /\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|ag|se|sa|nv|the)\b/g;
const bare = (name: string) => name.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").replace(LEGAL_FORM, "").replace(/\s+/g, " ").trim();

/** The register writes "Microsoft Corporation", the votes "Microsoft Corp.": the one company that differs only in its legal form. */
function sameCompany(votes: Votes, name: string): Company | null {
  const wanted = bare(name);
  const found = votes.companies.filter((c) => c.names.some((n) => bare(n) === wanted));
  return wanted && found.length === 1 ? findCompany(votes, found[0].name) : null;
}

/** The companies whose votes are stored, by the names the answer gives them. */
export function useVoteRecords(companies: string[]): { data: Records | null; failed: boolean } {
  const cube = useQuery({ queryKey: votingKeys.cube, queryFn: votingApi.cube, staleTime: 5 * 60_000 });
  const guidelines = useQuery({ queryKey: votingKeys.guidelines, queryFn: votingApi.guidelines, staleTime: Infinity });
  const asked = companies.join("\n");
  const data = useMemo(() => {
    if (!cube.data || !guidelines.data) return null;
    const votes = votesOf(cube.data);
    const records = asked.split("\n").flatMap((name) => {
      const company = findCompany(votes, name) ?? sameCompany(votes, name);
      return company ? [{ company, selected: select(votes, company.filters) }] : [];
    });
    return { votes, names: namesOf(votes, guidelines.data), records };
  }, [cube.data, guidelines.data, asked]);
  return { data, failed: cube.isError || guidelines.isError };
}
