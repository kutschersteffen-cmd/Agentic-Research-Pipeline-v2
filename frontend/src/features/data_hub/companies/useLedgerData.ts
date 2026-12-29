import { apiMessage } from "../../../lib/apiError";
import type { S } from "../../../types";
import { useCompanyRatings, useHolders, useLedgerTab, useRiskFactors, useStewardship, useStoredFiles } from "./companyQueries";
import { engagementRows } from "./companyStewardship";
import { useInvolvement } from "./involvement";
import type { LedgerData } from "./ledgerBlocks";
import { useCompanyGroups } from "./useCompanyGroups";

/** A tab's content; `empty` stands in for a part that failed. The API's `content` is one of ten shapes, told apart by the tab asked for. */
const contentOf = <T extends object>(tab: ReturnType<typeof useLedgerTab>, empty: T): T => ({ ...empty, ...(tab.data?.content as Partial<T> | undefined) });

/** Reads everything the ledger shows. `data` is there once every part answered or failed, so no block appears late and moves the others. */
export function useLedgerData(head: S["LedgerHead"]): { data: LedgerData | null; error: string } {
  const profile = useLedgerTab(head.id, "profile");
  const activities = useLedgerTab(head.id, "activities");
  const trends = useLedgerTab(head.id, "trends");
  const finances = useLedgerTab(head.id, "finances");
  const segments = useLedgerTab(head.id, "segments");
  const relations = useLedgerTab(head.id, "relations");
  const transition = useLedgerTab(head.id, "transition");
  const sources = useLedgerTab(head.id, "sources");
  const involvement = useInvolvement(head.id);
  const risks = useRiskFactors(head.id);
  const { room, dialogue, meetings } = useStewardship(head.id);
  const ratings = useCompanyRatings(head);
  const files = useStoredFiles(head.id);
  const holdings = useHolders(head.id);
  const groups = useCompanyGroups();

  const readBy = {
    company: [profile, activities], themes: [activities], financials: [trends, finances], segments: [segments], involvement: [involvement], risks: [risks], transition: [transition],
    stewardship: [room, dialogue, meetings], relations: [relations], portfolios: [holdings], ratings: [ratings], documents: [sources, files],
  };
  const parts = Object.values(readBy).flat();
  const failed = parts.find((p) => p.error)?.error;
  const error = failed ? apiMessage(failed) : "";
  if (parts.some((p) => p.isPending) || !groups.settled) return { data: null, error };
  return {
    error,
    data: {
      failed: new Set(Object.entries(readBy).filter(([, used]) => used.some((p) => p.error)).map(([block]) => block)),
      head, holders: holdings.holders, risks: risks.data?.risks ?? [], ratings: ratings.data ?? [], meetings: meetings.data ?? [], files: files.data?.length ?? 0, involvement: involvement.data,
      engagements: engagementRows(room.data?.engagements ?? [], dialogue.data ?? []),
      groups: groups.all.filter((g) => g.kind === "companies" && !!g.members?.includes(head.id)),
      profile: contentOf<Partial<S["ProfileContent"]>>(profile, {}),
      activities: contentOf<S["ActivitiesContent"]>(activities, { classifications: [], themes: [], tracked_themes: [], exposures: [], drivers: [] }),
      trends: contentOf<S["TrendsContent"]>(trends, { years: [], series: {}, cagr_pct: null }),
      finances: contentOf<S["SeriesContent"]>(finances, { years: [], series: {} }),
      segments: contentOf<S["SegmentsContent"]>(segments, { fy: null, axes: [] }),
      relations: contentOf<S["RelationsContent"]>(relations, { out: [], in: [] }),
      transition: contentOf<S["TransitionContent"]>(transition, { rows: [] }),
      sources: contentOf<S["SourcesContent"]>(sources, { documents: [], runs: [], provider_loads: [] }),
    },
  };
}
