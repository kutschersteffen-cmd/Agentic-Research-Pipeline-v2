import { useQuery } from "@tanstack/react-query";
import { caseStudyApi, caseStudyKeys } from "./caseStudies";

/** `Version 3, Call`: the newest version of an engagement's case study and what made it. */
export function NewestVersion({ engagementId }: { engagementId: string }) {
  const versions = useQuery({ queryKey: caseStudyKeys.versions(engagementId), queryFn: () => caseStudyApi.versions(engagementId) });
  const newest = versions.data?.at(-1);
  if (versions.isError) return <>Could not be loaded</>;
  return <>{newest ? `Version ${newest.version}, ${newest.cause}` : "Loading…"}</>;
}
