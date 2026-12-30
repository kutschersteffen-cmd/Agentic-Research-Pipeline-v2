import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import type { ThemeRef } from "../theme-builder/address";

type Day = { day: string | null; kind: string } | null;
/** What ARP has of one company of the index, whatever the filters say (`GET …/companies/coverage`, slice 1 of spec theme-lab-three-pages). */
export interface Coverage {
  company_id: string;
  reports: number;
  newest_report: Day;
  oldest_report: Day;
  values: number;
  newest_value: string | null;
  oldest_value: string | null;
  fetchable: boolean;
}

export const useCoverage = (t: ThemeRef, enabled: boolean) =>
  useQuery({
    queryKey: ["theme-builder", "coverage", t.taxonomyId, t.version],
    enabled,
    queryFn: async () => unwrap(await typedApi.GET("/api/theme-builder/themes/{taxonomy_id}/{version}/companies/coverage" as never, { params: { path: { taxonomy_id: t.taxonomyId, version: t.version } } } as never) as never) as Coverage[],
  });
