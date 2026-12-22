import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { ReviewQueueItem } from "../components/theme_lab/themeLabModel";
import { errorDetail } from "./themeLayers";

// The review queue of a theme run on Theme Lab's Review screen (spec theme-lab-real-data, slice 2).

type Row = {
  item_key: string;
  company_id?: string;
  name?: string;
  activity_name?: string;
  exposure_estimate?: string;
  confidence?: number;
  adjudicator_rationale?: string;
};
type Decision = {
  decision: string;
  comment?: string | null;
  reviewer?: string | null;
  user_id?: string | null;
};
type Queue = { pending: Row[]; decided: { item: Row; decision: Decision }[] };

export type ReviewVerdict = "approve" | "edit" | "reject";

const BUCKET: Record<string, string> = { pure_play: "High", significant: "Medium", minor: "Low", none: "None" };
const STATUS: Record<string, ReviewQueueItem["status"]> = {
  approve: "Approved", edit: "Overridden", reject: "Rejected", escalate: "Escalated",
};

function toItem(row: Row, decided?: Decision): ReviewQueueItem {
  const bucket = BUCKET[row.exposure_estimate ?? ""] ?? "None";
  return {
    id: row.item_key,
    issuerId: row.company_id ?? row.item_key,
    issuerName: row.name ?? row.company_id ?? row.item_key,
    claim: `${row.activity_name ?? "Activity"}: ${bucket} exposure`,
    extractedValue: bucket,
    confidence: row.confidence ?? 0,
    sourceDoc: row.activity_name ?? "Run evidence",
    passage: row.adjudicator_rationale ?? "",
    status: decided ? (STATUS[decided.decision] ?? "Escalated") : "Pending",
    ...(decided ? { decision: decided.decision, rationale: decided.comment ?? "", decidedBy: decided.user_id ?? decided.reviewer ?? "" } : {}),
  };
}

/** The latest completed run's review queue (pending first, then decided) and the call that records one decision. */
export function useThemeReview(runId: string | null, onDecided: (message: string) => void) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const queueQ = useQuery({
    queryKey: ["rd-lab-review-queue", runId],
    enabled: Boolean(runId),
    queryFn: async () => (await api.getThemeReviewQueue(runId!)) as unknown as Queue,
  });
  const decideMut = useMutation({
    mutationFn: (v: { itemKey: string; decision: ReviewVerdict; comment: string; value?: string }) =>
      api.submitThemeReview(runId!, {
        item_key: v.itemKey,
        decision: v.decision,
        comment: v.comment,
        edited_value: v.decision === "edit" ? { value: v.value } : null,
      }),
    onSuccess: async (_, v) => {
      setError(null);
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["rd-lab-review-queue", runId] }),
        qc.invalidateQueries({ queryKey: ["rd-lab-theme-results"] }), // Step 4 and Research read the decided tier
      ]);
      onDecided(`Recorded ${v.decision} for ${v.itemKey}.`);
    },
    onError: (err) => setError(errorDetail(err)),
  });
  const q = queueQ.data;
  const items = q ? [...q.pending.map((r) => toItem(r)), ...q.decided.map((d) => toItem(d.item, d.decision))] : [];
  return {
    items,
    loading: Boolean(runId) && queueQ.isPending,
    noRun: !runId,
    error: error ?? (queueQ.isError ? errorDetail(queueQ.error) : null),
    deciding: decideMut.isPending,
    decide: (itemKey: string, decision: ReviewVerdict, comment: string, value?: string) =>
      decideMut.mutate({ itemKey, decision, comment, value }),
  };
}
