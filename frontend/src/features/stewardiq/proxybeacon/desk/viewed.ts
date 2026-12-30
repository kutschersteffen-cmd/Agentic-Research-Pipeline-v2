import { useQuery } from "@tanstack/react-query";
import { engineApi } from "../engine/api";
import type { Content } from "../engine/rule";
import { HOUSE, policiesApi, policyKeys, type VotingPolicy } from "../policies";
import { useViewedPolicyName, viewedPolicy } from "../policyViewed";
import { votesApi } from "../votes";

export type Viewed = { policy: VotingPolicy | null; name: string; isHouse: boolean };

/** The policy a person looks at (their choice in this browser; the house policy until they choose another). */
export function useViewed(): Viewed {
  const list = useQuery({ queryKey: policyKeys.list, queryFn: policiesApi.list });
  const chosen = useViewedPolicyName();
  const policy = list.data ? viewedPolicy(list.data, chosen) : null;
  const name = policy?.name ?? HOUSE;
  return { policy, name, isHouse: !policy || policy.name === HOUSE };
}

export type Judged = { meeting_id: string; direction: string; trace: Record<string, unknown>[] };

/** What a policy other than the house policy says on the items of these meetings: `item_id → direction and trace`. Null for the house policy,
 * whose recommendations are stored with the items. */
export function useViewedJudgements(viewed: Viewed, meetingIds: string[]): { judged: Map<string, Judged> | null; pending: boolean; error: Error | null } {
  const version = viewed.policy?.version ?? 0;
  const content = useQuery({ queryKey: policyKeys.content(version), queryFn: () => votesApi.version(version), enabled: !viewed.isHouse && viewed.policy != null });
  const ids = meetingIds.join(",");
  const evaluated = useQuery({
    queryKey: ["stewardiq", "vote", "viewed-evaluation", version, ids],
    queryFn: () => engineApi.evaluationsOn(content.data as Content, meetingIds),
    enabled: !viewed.isHouse && content.data != null && meetingIds.length > 0,
    staleTime: 30_000,
  });
  if (viewed.isHouse) return { judged: null, pending: false, error: null };
  const judged = new Map<string, Judged>();
  for (const m of evaluated.data?.meetings ?? []) for (const i of m.items) judged.set(i.item_id, { meeting_id: m.meeting_id, direction: i.direction, trace: (i.trace ?? []) as Record<string, unknown>[] });
  const error = content.error ?? evaluated.error;
  return { judged, pending: !error && !evaluated.isSuccess && meetingIds.length > 0, error };
}
