import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { SourcePanel } from "../../../components/SourcePanel";
import { TransitionSection } from "../../../pages/company/TransitionSection";
import { FactTrailPanel } from "../../../pages/company/FactTrailPanel";
import { primaryCitation } from "../../../pages/company/companyQuery";
import type { FactCitation, FactTrail, S } from "../../../types";
import type { OpenSource } from "./CompanyPage";
import { apiMessage } from "../../../lib/apiError";

/** A stored file opens in the panel's viewer at its page; a web link opens in a new tab; a citation with neither says so. */
function openCitation(c: FactCitation, openSource: OpenSource, noFile: () => void) {
  if (c.source_filename) {
    const src = `${api.documentRawUrl(c.company_id, c.doc_type, c.source_filename)}${c.page != null ? `#page=${c.page}` : ""}`;
    openSource({ title: c.title, detail: c.page != null ? `p. ${c.page}` : undefined, node: (close) => <SourcePanel inPanel source={{ title: c.title, src }} onClose={close} /> });
  } else if (c.source_url && /^https?:\/\//i.test(c.source_url)) window.open(c.source_url, "_blank", "noopener");
  else noFile();
}

/** The older transition-plan alignment of the company (capex headline, delivery KPIs, plan actions, targets, abatement, phase-out,
 * assumptions, consistency), kept on the Transition tab under the indicators. A fact figure opens its primary citation in the panel,
 * else its trail. Nothing shows while it loads or when the API does not know the company, so the tab keeps the spec's two headings. */
export function PlanAlignment({ head, openSource }: { head: S["LedgerHead"]; openSource: OpenSource }) {
  const q = useQuery({ queryKey: ["transition", "plan", head.id], queryFn: () => api.getCompanyTransition(head.id), retry: false, staleTime: 60_000 });
  const showTrail = (t: FactTrail | null, error: string) => openSource({
    title: t?.field_id ?? "Fact trail", detail: [t?.period_end, t?.basis].filter(Boolean).join(" · ") || undefined,
    node: (close) => <FactTrailPanel trail={t} error={error} onClose={close} onOpenCitation={(c) => openCitation(c, openSource, () => showTrail(t, `“${c.title}” has no stored file to open.`))} />,
  });
  const openFact = (factId: number) => {
    api.getFactTrail(factId).then(
      (t) => {
        const c = primaryCitation(t);
        if (c) openCitation(c, openSource, () => showTrail(t, ""));
        else showTrail(t, "");
      },
      (e: Error) => showTrail(null, apiMessage(e)),
    );
  };
  if (q.isPending || (q.isError && q.error.message.startsWith("404"))) return null;
  if (q.isError) return <p className="error-text" role="alert">{apiMessage(q.error)}</p>;
  return <TransitionSection data={q.data} error="" onOpenFact={openFact} heading="Plan alignment" />;
}
