import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CompanyTimelineEventOut } from "./analyticsApi";

const C_NAVY = "#0B1F3A";
const C_PETROL = "#2E9AA6";
const C_VIOLET = "#6D4C9E";
const C_GREEN = "#1E6B4B";
const C_RED = "#B8434A";
const C_AMBER = "#C98A2E";

type AgendaFilter = "all" | "against" | "repeat_item" | "repeat_reason";

const DWS_GUIDELINE_TITLES: Record<string, string> = {
  "1.1.1.b": "Climate Risk Board Accountability",
  "1.1.3": "Annual Board Elections (Declassified Board)",
  "1.1.5": "Separation of Chair and CEO Roles",
  "1.1.9": "Director Overboarding / Mandate Limits",
  "1.1.10": "Incumbent Governance & Risk Oversight",
  "1.1.11": "Board & Key Committee Independence",
  "1.1.24": "Social & Ethics Committee Independence",
  "1.2.8": "Individual vs. Bundled Block Discharge",
  "2.1.1": "Executive Remuneration Structure & Caps",
  "2.1.2": "Clawback, Malus & Deferral Disclosure",
  "3.2.8": "External Auditor Tenure & Rotation",
  "4.2.7": "Equal Voting Rights (One Share, One Vote)",
  "7.2.4": "Non-Preemptive Capital Dilution Cap (10%)",
};

export type GuidelineSelection = {
  clause: string;
  title: string;
  topic: string;
  kind: "same_reason" | "same_item";
  years: number[];
};

type Connector = {
  key: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  kind: "same_reason" | "same_item";
  threadKey: string;
  label: string;
  clause: string;
  topic: string;
  years: number[];
};

function voteColor(vote: string): string {
  const v = vote.trim().toLowerCase();
  if (v === "for") return C_GREEN;
  if (v === "against") return C_RED;
  if (v === "abstain") return C_VIOLET;
  if (v === "withhold") return C_AMBER;
  return "var(--arp-ink3)";
}

export function CompanyTimeline({
  companyName,
  events,
  forceTable = false,
  selectedMeetingId,
  onSelectEvent,
  onSelectGuideline,
}: {
  companyName: string;
  events: CompanyTimelineEventOut[];
  forceTable?: boolean;
  selectedMeetingId: number | null;
  onSelectEvent: (ev: CompanyTimelineEventOut) => void;
  onSelectGuideline?: (gl: GuidelineSelection) => void;
}) {
  const [agendaFilter, setAgendaFilter] = useState<AgendaFilter>("all");
  const [activeThread, setActiveThread] = useState<string | null>(null);
  const [hoveredLine, setHoveredLine] = useState<{ label: string; x: number; y: number; kind: "same_reason" | "same_item" } | null>(null);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const itemRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [svgSize, setSvgSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });

  const filteredByEvent = useMemo(() => {
    return events.map((ev) => {
      const full = ev.agenda ?? [];
      const shown = full.filter((item) => {
        if (agendaFilter === "against") return Boolean(item.voted_against_mgmt);
        if (agendaFilter === "repeat_item") return (item.repeat_item_years?.length ?? 0) >= 2;
        if (agendaFilter === "repeat_reason") return (item.repeat_reason_years?.length ?? 0) >= 2;
        return true;
      });
      return { ev, items: shown };
    });
  }, [events, agendaFilter]);

  const recalcConnectors = () => {
    const root = canvasRef.current;
    if (!root) return;
    const rRect = root.getBoundingClientRect();
    setSvgSize({ w: root.scrollWidth, h: root.scrollHeight });

    // Group recurring dissent DOM nodes by thread key (same policy guideline OR same agenda topic)
    type NodeInfo = { year: number; key: string; rect: DOMRect; label: string; clause: string; topic: string };
    const byReason = new Map<string, NodeInfo[]>();
    const byTopic = new Map<string, NodeInfo[]>();

    filteredByEvent.forEach(({ ev, items }) => {
      items.forEach((item, idx) => {
        if (!item.voted_against_mgmt) return;
        const domKey = `${ev.meeting_id}-${idx}`;
        const el = itemRefs.current.get(domKey);
        if (!el) return;
        const rect = el.getBoundingClientRect();
        if ((item.repeat_reason_years?.length ?? 0) >= 2 && item.policy_clause) {
          const rk = `reason:${item.policy_clause}`;
          const list = byReason.get(rk) ?? [];
          if (!list.some((x) => x.year === ev.year)) {
            const glTitle = DWS_GUIDELINE_TITLES[item.policy_clause] ?? "DWS Corporate Governance Guideline";
            list.push({
              year: ev.year,
              key: domKey,
              rect,
              label: `§${item.policy_clause} — ${glTitle}`,
              clause: item.policy_clause,
              topic: item.topic_key ?? "",
            });
            byReason.set(rk, list);
          }
        } else if ((item.repeat_item_years?.length ?? 0) >= 2 && item.topic_key) {
          const tk = `topic:${item.topic_key}`;
          const list = byTopic.get(tk) ?? [];
          if (!list.some((x) => x.year === ev.year)) {
            list.push({
              year: ev.year,
              key: domKey,
              rect,
              label: `Repeated item: ${item.topic_key}`,
              clause: item.policy_clause ?? "",
              topic: item.topic_key,
            });
            byTopic.set(tk, list);
          }
        }
      });
    });

    const out: Connector[] = [];
    const addLinks = (groups: Map<string, NodeInfo[]>, kind: "same_reason" | "same_item") => {
      groups.forEach((nodes, threadKey) => {
        if (nodes.length < 2) return;
        nodes.sort((a, b) => a.year - b.year);
        const years = nodes.map((n) => n.year);
        for (let i = 0; i < nodes.length - 1; i++) {
          const a = nodes[i];
          const b = nodes[i + 1];
          out.push({
            key: `${threadKey}-${a.key}-${b.key}`,
            x1: a.rect.right - rRect.left + root.scrollLeft,
            y1: a.rect.top + a.rect.height / 2 - rRect.top + root.scrollTop,
            x2: b.rect.left - rRect.left + root.scrollLeft,
            y2: b.rect.top + b.rect.height / 2 - rRect.top + root.scrollTop,
            kind,
            threadKey,
            label: a.label,
            clause: a.clause,
            topic: a.topic,
            years,
          });
        }
      });
    };
    addLinks(byReason, "same_reason");
    addLinks(byTopic, "same_item");
    setConnectors(out);
  };

  useLayoutEffect(() => {
    if (forceTable) return;
    const raf = requestAnimationFrame(recalcConnectors);
    return () => cancelAnimationFrame(raf);
  }, [filteredByEvent, forceTable]); // eslint-disable-line react-hooks/exhaustive-deps -- recalcConnectors reads the DOM; rerun on these inputs

  useEffect(() => {
    if (forceTable) return;
    const onResize = () => recalcConnectors();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [filteredByEvent, forceTable]); // eslint-disable-line react-hooks/exhaustive-deps -- recalcConnectors reads the DOM; rerun on these inputs

  if (!events.length) {
    return <p className="vs-empty">Select a company above to inspect its multi-year voting agenda timeline.</p>;
  }

  if (forceTable) {
    return (
      <table className="pb-rows vs-table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Item</th>
            <th>Agenda Proposal</th>
            <th>Vote</th>
            <th>Recurrence</th>
            <th>Guideline &amp; Reason</th>
          </tr>
        </thead>
        <tbody>
          {filteredByEvent.flatMap(({ ev, items }) =>
            items.map((item, idx) => (
              <tr
                key={`${ev.meeting_id}-${idx}`}
                aria-selected={selectedMeetingId === ev.meeting_id}
                onClick={() => onSelectEvent(ev)}
              >
                <td className="vs-mono">{ev.meeting_date}</td>
                <td className="vs-mono">{item.item_number}</td>
                <td>{item.proposal_text}</td>
                <td className="vs-mono" style={{ color: voteColor(item.dws_vote ?? ""), fontWeight: 600 }}>
                  {item.dws_vote || "—"}
                </td>
                <td className="vs-mono">
                  {(item.repeat_reason_years?.length ?? 0) >= 2
                    ? `Same reason (${item.repeat_reason_years?.length} yrs)`
                    : (item.repeat_item_years?.length ?? 0) >= 2
                      ? `Repeat item (${item.repeat_item_years?.length} yrs)`
                      : "—"}
                </td>
                <td className="vs-muted">
                  {item.policy_clause && <span className="vs-mono">§{item.policy_clause} </span>}
                  {item.rationale || "—"}
                </td>
              </tr>
            )),
          )}
        </tbody>
      </table>
    );
  }

  return (
    <div className="vs-tl-wrap">
      {/* Canvas Legend & Agenda Filter Pills */}
      <div className="vs-tl-controls">
        <div className="vs-year-pills" role="group" aria-label="Filter timeline agenda items">
          {(
            [
              ["all", "Full Agenda"],
              ["against", "Votes Against Mgmt"],
              ["repeat_item", "Repeated Same Item"],
              ["repeat_reason", "Repeated Same Reason"],
            ] as [AgendaFilter, string][]
          ).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              className={agendaFilter === k ? "vs-pill active" : "vs-pill"}
              onClick={() => {
                setAgendaFilter(k);
                setActiveThread(null);
              }}
            >
              {lbl}
            </button>
          ))}
        </div>

        <div className="vs-legend">
          <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_GREEN }} />For</span>
          <span className="vs-legend-item"><span className="vs-swatch" style={{ background: "transparent", border: `1.5px solid ${C_RED}`, width: 13 }} />Repeated — Same Reason</span>
          <span className="vs-legend-item"><span className="vs-swatch" style={{ background: "transparent", border: `1.5px dashed ${C_VIOLET}`, width: 13 }} />Repeated — Same Item</span>
          <span className="vs-legend-item"><span className="vs-swatch" style={{ background: C_PETROL }} />Timeline Node</span>
        </div>
      </div>

      {/* Large Horizontal Timeline Canvas */}
      <div className="vs-canvas-scroll" aria-label={`Multi-year agenda timeline for ${companyName}`}>
        <div className="vs-canvas" ref={canvasRef}>
          {/* Cross-Year Recurring Dissent SVG Arcs (hover for guideline tooltip, click for right panel) */}
          {svgSize.w > 0 && connectors.length > 0 && (
            <svg className="vs-canvas-svg" width={svgSize.w} height={svgSize.h}>
              {connectors.map((c) => {
                const dx = Math.max(26, (c.x2 - c.x1) * 0.48);
                const d = `M ${c.x1} ${c.y1} C ${c.x1 + dx} ${c.y1}, ${c.x2 - dx} ${c.y2}, ${c.x2} ${c.y2}`;
                const isSameReason = c.kind === "same_reason";
                const dimmed = activeThread !== null && activeThread !== c.threadKey;
                const lit = activeThread === c.threadKey;
                const midX = (c.x1 + c.x2) / 2;
                const midY = (c.y1 + c.y2) / 2;
                return (
                  <g key={c.key} opacity={dimmed ? 0.12 : lit ? 0.95 : 0.6}>
                    <path
                      d={d}
                      fill="none"
                      stroke={isSameReason ? C_RED : C_VIOLET}
                      strokeWidth={lit ? 2 : 1.25}
                      strokeDasharray={isSameReason ? undefined : "4 3"}
                    />
                    <circle cx={c.x1} cy={c.y1} r={2.2} fill={isSameReason ? C_RED : C_VIOLET} />
                    <circle cx={c.x2} cy={c.y2} r={2.2} fill={isSameReason ? C_RED : C_VIOLET} />
                    <path
                      d={d}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={14}
                      style={{ pointerEvents: "stroke", cursor: "pointer" }}
                      onMouseEnter={() => {
                        setActiveThread(c.threadKey);
                        setHoveredLine({ label: `${c.label} (${c.years.length} yrs · click for guideline)`, x: midX, y: midY, kind: c.kind });
                      }}
                      onMouseLeave={() => {
                        setActiveThread(null);
                        setHoveredLine(null);
                      }}
                      onClick={(e) => {
                        e.stopPropagation();
                        setHoveredLine(null);
                        onSelectGuideline?.({
                          clause: c.clause,
                          title: DWS_GUIDELINE_TITLES[c.clause] ?? c.label,
                          topic: c.topic,
                          kind: c.kind,
                          years: c.years,
                        });
                      }}
                    />
                  </g>
                );
              })}
            </svg>
          )}
          {hoveredLine && (
            <div
              role="tooltip"
              style={{
                position: "absolute",
                left: hoveredLine.x,
                top: Math.max(4, hoveredLine.y - 34),
                transform: "translateX(-50%)",
                zIndex: 10,
                pointerEvents: "none",
                padding: "5px 10px",
                borderRadius: 2,
                background: C_NAVY,
                color: "#ffffff",
                fontSize: 12,
                whiteSpace: "nowrap",
                boxShadow: "0 4px 12px rgba(11, 31, 58, 0.22)",
              }}
            >
              {hoveredLine.label}
            </div>
          )}

          {/* Horizontal Timeline Rail */}
          <div className="vs-rail-line" aria-hidden="true" />

          {/* Year Columns: Node on top, Full Meeting Agenda directly underneath */}
          <div className="vs-canvas-cols" style={{ gridTemplateColumns: `repeat(${events.length}, minmax(260px, 1fr))` }}>
            {filteredByEvent.map(({ ev, items }) => {
              const selected = selectedMeetingId === ev.meeting_id;
              return (
                <div key={ev.meeting_id} className="vs-year-col">
                  {/* Year / Meeting Node on Timeline */}
                  <button
                    type="button"
                    className={`vs-year-node ${selected ? "active" : ""}`}
                    onClick={() => onSelectEvent(ev)}
                  >
                    <span className="vs-node-dot" style={{ background: selected ? C_PETROL : C_NAVY }} />
                    <div className="vs-node-top">
                      <strong className="vs-mono">{ev.year}</strong>
                      <span className="vs-mono vs-muted">{ev.meeting_date} · {ev.meeting_type}</span>
                    </div>
                    <div className="vs-node-bar">
                      <div style={{ width: `${(ev.for_rate_pct ?? 0).toFixed(1)}%`, background: C_GREEN }} />
                      <div style={{ width: `${(ev.dissent_rate_pct ?? 0).toFixed(1)}%`, background: C_RED }} />
                    </div>
                    <div className="vs-node-stats vs-mono">
                      <span style={{ color: C_GREEN }}>{(ev.for_rate_pct ?? 0).toFixed(0)}% FOR</span>
                      <span style={{ color: (ev.dissent_count ?? 0) > 0 ? C_RED : "var(--arp-ink3)" }}>
                        {ev.dissent_count ?? 0} against · {ev.proposals_total ?? 0} items
                      </span>
                    </div>
                  </button>

                  {/* Full Meeting Agenda List Below Node */}
                  <div className="vs-agenda-list">
                    {items.map((item, idx) => {
                      const domKey = `${ev.meeting_id}-${idx}`;
                      const sameReason = (item.repeat_reason_years?.length ?? 0) >= 2 && Boolean(item.policy_clause);
                      const repeatItem = (item.repeat_item_years?.length ?? 0) >= 2;
                      const threadKey = sameReason
                        ? `reason:${item.policy_clause}`
                        : repeatItem
                          ? `topic:${item.topic_key}`
                          : null;
                      const dimmed = activeThread !== null && threadKey !== activeThread;
                      const highlighted = activeThread !== null && threadKey === activeThread;

                      return (
                        <div
                          key={domKey}
                          ref={(el) => {
                            if (el) itemRefs.current.set(domKey, el);
                            else itemRefs.current.delete(domKey);
                          }}
                          className={`vs-ag-row ${item.voted_against_mgmt ? "against" : ""} ${sameReason ? "same-reason" : repeatItem ? "repeat-item" : ""} ${highlighted ? "lit" : ""} ${dimmed ? "dim" : ""}`}
                          onMouseEnter={() => {
                            if (threadKey) setActiveThread(threadKey);
                          }}
                          onMouseLeave={() => {
                            if (threadKey) setActiveThread(null);
                          }}
                          onClick={() => onSelectEvent(ev)}
                        >
                          <div className="vs-ag-top">
                            <span className="vs-mono vs-muted">#{item.item_number || idx + 1}</span>
                            <span className="vs-ag-vote vs-mono" style={{ color: voteColor(item.dws_vote ?? "") }}>
                              {item.dws_vote || "—"}
                            </span>
                          </div>
                          <div className="vs-ag-title">{item.proposal_text}</div>
                          {(sameReason || repeatItem) && (
                            <div className="vs-ag-flags">
                              {sameReason && (
                                <span className="vs-flag-reason vs-mono">
                                  Same reason §{item.policy_clause} · {item.repeat_reason_years?.length} yrs
                                </span>
                              )}
                              {!sameReason && repeatItem && (
                                <span className="vs-flag-item vs-mono">
                                  Repeat item · {item.repeat_item_years?.length} yrs
                                </span>
                              )}
                            </div>
                          )}
                          {(item.policy_clause || item.rationale) && (
                            <div className="vs-ag-reason">
                              {item.policy_clause && <strong className="vs-mono">§{item.policy_clause}</strong>}{" "}
                              {item.rationale}
                            </div>
                          )}
                        </div>
                      );
                    })}
                    {items.length === 0 && <p className="vs-muted">No matching agenda items.</p>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
