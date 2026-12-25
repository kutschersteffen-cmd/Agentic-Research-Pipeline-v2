import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { Icon } from "../../../../components/Icon";
import { Modal } from "../../../../components/ui/Modal";
import type { ResearchedMeeting } from "../reviews";
import type { Position, Rule } from "../votes";
import { engineApi, engineKeys } from "./api";
import { RESULT, criterionName } from "./labels";
import { ruleSentence, whoLabel, type Ctx } from "./rule";
import { BLANK, TEMPLATES, ruleFromTemplate, templateIcon } from "./templates";

// "New rule": from scratch or from one of the eight templates. A template says whether ARP has the data it reads.

type Props = { ctx: Ctx; taken: string[]; meetings: ResearchedMeeting[]; onPick: (rule: Rule, position: Position) => void; onClose: () => void };
const SAMPLE = 20;

/** The criteria each template misses on the newest researched meetings: `{ rule_id: { meetings, keys } }`. */
function useTemplateStatus(templates: { rule: Rule; position: Position }[], meetings: ResearchedMeeting[]) {
  const ids = meetings.slice(0, SAMPLE).map((m) => m.meeting_id);
  const content = { positions: templates.map((t) => t.position), rules: templates.map((t) => t.rule), tests: [] };
  return useQuery({
    queryKey: [...engineKeys.criteria, "template-status", ids.join(",")],
    enabled: ids.length > 0,
    staleTime: 60_000,
    queryFn: async () => {
      const { meetings: out } = await engineApi.evaluationsOn(content, ids);
      const status = new Map<string, { meetings: Set<string>; keys: Set<string> }>(templates.map((t) => [t.rule.rule_id, { meetings: new Set(), keys: new Set() }]));
      for (const m of out) {
        for (const item of m.items) {
          for (const e of (item.trace ?? []) as { rule_id?: string; outcome: string; reason: string }[]) {
            const s = e.rule_id ? status.get(e.rule_id) : undefined;
            if (!s || e.outcome !== "missing") continue;
            s.meetings.add(m.meeting_id);
            e.reason.split("; ").forEach((part) => s.keys.add(part.split(":")[0]));
          }
        }
        for (const u of (m.unplaced ?? []) as { rule_id: string; missing: string[] }[]) {
          const s = status.get(u.rule_id);
          if (s && u.missing.length) { s.meetings.add(m.meeting_id); u.missing.forEach((k) => s.keys.add(k)); }
        }
      }
      return { status, total: ids.length };
    },
  });
}

export function NewRule({ ctx, taken, meetings, onPick, onClose }: Props) {
  const templates = useMemo(() => TEMPLATES.map((t) => ({ t, ...ruleFromTemplate(t, taken) })), [taken]);
  const status = useTemplateStatus(templates, meetings);
  return (
    <Modal title="New rule" onClose={onClose}>
      <div className="pe-templates">
        <button type="button" className="pe-template" onClick={() => { const { rule, position } = ruleFromTemplate(BLANK, taken); onPick(rule, position); }}>
          <span className="pe-template-head"><Icon name="Add" />Start from scratch</span>
          <span className="pd-quiet">Choose criteria, person and result yourself.</span>
        </button>
        {templates.map(({ t, rule, position }) => {
          const s = status.data?.status.get(rule.rule_id);
          const missing = s && s.meetings.size > 0;
          return (
            <button key={t.name} type="button" className="pe-template" onClick={() => onPick(rule, position)}>
              <span className="pe-template-head"><Icon name={templateIcon(t.name)} />{t.name}</span>
              <span className="pd-quiet">{ruleSentence(rule, ctx)}: {RESULT[rule.result ?? "against"].toLowerCase()}, {whoLabel(rule).toLowerCase()}.</span>
              {status.data && s && (
                <span className="pe-data" data-missing={missing || undefined}>
                  <Icon name={missing ? "Alert" : "Done"} />
                  {missing ? `Data missing for ${s.meetings.size} of ${status.data.total} meetings` : "Data available"}
                  {missing && <span className="pd-quiet pe-line">{[...s.keys].map((k) => criterionName(k, ctx.rows.get(k))).join(", ")}</span>}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </Modal>
  );
}
