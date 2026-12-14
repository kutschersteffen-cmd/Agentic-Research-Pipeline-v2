import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { assessApi } from "../../lib/frameworkAssess";
import type { Scoring } from "../../lib/frameworks";
import { ScoreLine } from "./FrameworkCompanyTabs";

/** `Try it on a company`: the score line of one of the framework's companies under `scoring`, which is not stored
 * (spec design-studio-part2, slice 11). The Scoring page passes the live scoring, builder step 4 the draft's. */
export function TryOnCompany({ frameworkId, scoring }: { frameworkId: string; scoring: Scoring }) {
  const [ref, setRef] = useState("");
  const companies = useQuery({ queryKey: ["framework-companies", frameworkId], queryFn: () => assessApi.companies(frameworkId) });
  const tried = useQuery({
    queryKey: ["framework-try", frameworkId, ref, scoring],
    queryFn: () => assessApi.tryScoring(frameworkId, ref, scoring),
    enabled: ref !== "",
    retry: false,
  });
  return (
    <section className="card ti-card try-company">
      <label className="field-label">
        Try it on a company
        <select value={ref} onChange={(e) => setRef(e.target.value)}>
          <option value="">Choose a company</option>
          {companies.data?.companies.map((c) => <option key={c.issuer_ref} value={c.issuer_ref}>{c.company}</option>)}
        </select>
      </label>
      {tried.error && <p className="error-text" role="alert">{tried.error.message}</p>}
      {tried.data && <ScoreLine d={tried.data} />}
    </section>
  );
}
