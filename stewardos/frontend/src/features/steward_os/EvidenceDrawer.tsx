import React, { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { ActorKey, apiRequest } from "../../api/typedClient";

interface ChunkEvidenceResponse {
  chunk: {
    chunk_id: string;
    doc_type: string;
    page_ref: string | null;
    access_scope: string;
    content: string;
    recorded_at: string;
  };
  issuer: {
    id: string;
    name: string;
    ticker: string;
    cik: string | null;
  } | null;
  filing: {
    id: string;
    form_type: string;
    accession_number: string;
    filing_date: string;
    fiscal_year: number;
    title: string;
    source_url: string;
  } | null;
  document_section: {
    header: string;
    paragraphs: string[];
    highlighted_passage: string;
  };
  internal_trace: {
    extracted_facts: Array<{
      id: string;
      fact_code: string;
      fact_label: string;
      value: string | number | boolean | null;
      verbatim_quote: string;
    }>;
    linked_recommendations: Array<{
      recommendation_id: string;
      resolution_id: string;
      policy_direction: string;
      final_direction: string;
      status: string;
      triggered_rule_ids: string[];
      policy_version: string;
    }>;
    ledger_calculations: Array<{
      kpi_code: string;
      kpi_label: string;
      value: number;
      unit: string;
      peer_median: number | null;
      period_end: string;
      source_filing_ref: string;
    }>;
  };
}

interface Props {
  actor: ActorKey;
  chunkId: string | null;
  focusLabel?: string | null;
  focusQuote?: string | null;
  onClose: () => void;
}

export function EvidenceDrawer({ actor, chunkId, focusLabel, focusQuote, onClose }: Props) {
  useEffect(() => {
    if (!chunkId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chunkId, onClose]);

  const evidenceQ = useQuery({
    queryKey: ["chunk-evidence", chunkId, actor],
    enabled: Boolean(chunkId),
    queryFn: () =>
      apiRequest<ChunkEvidenceResponse>(`/v1/context/chunks/${chunkId}`, {}, actor),
  });

  if (!chunkId) return null;

  const data = evidenceQ.data;

  return (
    <div
      className="sos-drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Original Filing & Evidence Trace"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside className="sos-drawer">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, paddingBottom: 14, borderBottom: "1px solid var(--arp-line)" }}>
          <div>
            <div className="sos-label">Original Document & Internal Evidence Trace</div>
            <h2 style={{ margin: "4px 0 0", fontSize: 19, fontWeight: 600 }}>
              {focusLabel ?? data?.filing?.title ?? data?.chunk.doc_type ?? "Loading evidence..."}
            </h2>
          </div>
          <button className="sos-btn-ghost" onClick={onClose} aria-label="Close evidence panel">
            Close (Esc)
          </button>
        </div>

        {evidenceQ.isLoading && <div className="sos-sub">Loading original filing section and trace...</div>}
        {evidenceQ.isError && (
          <div className="sos-sub sos-text-amber">
            Unable to load evidence: {(evidenceQ.error as Error).message}
          </div>
        )}

        {data && (
          <>
            {/* 1. Source Document Metadata */}
            <div className="sos-section" style={{ paddingTop: 0 }}>
              <dl className="sos-kv">
                <dt>Issuer</dt>
                <dd>
                  {data.issuer ? (
                    <>
                      <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                        {data.issuer.ticker}
                      </span>{" "}
                      {data.issuer.name} (CIK {data.issuer.cik ?? "—"})
                    </>
                  ) : (
                    "—"
                  )}
                </dd>
                <dt>Document</dt>
                <dd>
                  {data.filing ? (
                    <>
                      <b>{data.filing.form_type}</b> · Accession{" "}
                      <span style={{ fontFamily: "var(--font-mono)" }}>{data.filing.accession_number}</span> · Filed{" "}
                      {data.filing.filing_date}
                    </>
                  ) : (
                    data.chunk.doc_type
                  )}
                </dd>
                <dt>Section / Page</dt>
                <dd style={{ fontFamily: "var(--font-mono)", fontSize: 12.5 }}>
                  {data.chunk.page_ref ?? "Full excerpt"} · Chunk {data.chunk.chunk_id.slice(0, 12)}
                </dd>
                <dt>Chinese Wall</dt>
                <dd>
                  <span className="sos-status">
                    <span
                      className={`sos-dot ${
                        data.chunk.access_scope === "PUBLIC_STEWARDSHIP" ? "sos-dot-green" : "sos-dot-amber"
                      }`}
                    />
                    {data.chunk.access_scope}
                  </span>
                </dd>
                {data.filing && (
                  <>
                    <dt>Original SEC File</dt>
                    <dd>
                      <a
                        href={data.filing.source_url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: "var(--arp-teal)", fontFamily: "var(--font-mono)", fontSize: 12.5 }}
                      >
                        Open original {data.filing.form_type} on SEC EDGAR ↗
                      </a>
                    </dd>
                  </>
                )}
              </dl>
            </div>

            {/* 2. Original Filing Section (Warm Paper Reader) */}
            <div className="sos-section">
              <h3 className="sos-section-title">Original document section</h3>
              <div className="sos-paper-quote" style={{ display: "grid", gap: 10 }}>
                <div className="sos-paper-meta">{data.document_section.header}</div>
                {data.document_section.paragraphs.map((p, idx) => {
                  const isHighlighted = p === data.document_section.highlighted_passage;
                  return (
                    <p key={idx} style={{ margin: 0 }}>
                      {isHighlighted ? <span className="sos-paper-mark">{p}</span> : p}
                    </p>
                  );
                })}
                {focusQuote && (
                  <div style={{ borderTop: "1px solid var(--arp-paperEdge)", paddingTop: 8, fontSize: 13 }}>
                    <div className="sos-paper-meta">Selected verbatim claim</div>
                    <span className="sos-paper-mark">&ldquo;{focusQuote}&rdquo;</span>
                  </div>
                )}
              </div>
            </div>

            {/* 3. Internal Extraction Trace */}
            {data.internal_trace.extracted_facts.length > 0 && (
              <div className="sos-section">
                <h3 className="sos-section-title">
                  Deterministic facts extracted from this section ({data.internal_trace.extracted_facts.length})
                </h3>
                <div className="sos-table-wrap">
                  <table className="sos-table">
                    <thead>
                      <tr>
                        <th>Fact</th>
                        <th className="sos-num">Value</th>
                        <th>Code</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.internal_trace.extracted_facts.map((f) => (
                        <tr key={f.id}>
                          <td>{f.fact_label}</td>
                          <td className="sos-num">
                            <b>{String(f.value)}</b>
                          </td>
                          <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, color: "var(--arp-ink3)" }}>
                            {f.fact_code}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 4. Linked House Policy Evaluations */}
            {data.internal_trace.linked_recommendations.length > 0 && (
              <div className="sos-section">
                <h3 className="sos-section-title">
                  Linked policy evaluations ({data.internal_trace.linked_recommendations.length})
                </h3>
                <div className="sos-table-wrap">
                  <table className="sos-table">
                    <thead>
                      <tr>
                        <th>Direction</th>
                        <th>Status</th>
                        <th>Triggered Rules</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.internal_trace.linked_recommendations.map((r) => (
                        <tr key={r.recommendation_id}>
                          <td>
                            <span className="sos-status">
                              <span className={`sos-dot ${r.final_direction === "AGAINST" ? "sos-dot-red" : "sos-dot-green"}`} />
                              <b>{r.final_direction}</b>
                            </span>
                          </td>
                          <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5 }}>{r.status}</td>
                          <td style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, color: "var(--arp-amber)" }}>
                            {r.triggered_rule_ids.join(", ") || "No exceptions"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 5. Central Ledger Calculations */}
            {data.internal_trace.ledger_calculations.length > 0 && (
              <div className="sos-section">
                <h3 className="sos-section-title">Central company ledger KPIs</h3>
                <div className="sos-table-wrap">
                  <table className="sos-table">
                    <thead>
                      <tr>
                        <th>KPI</th>
                        <th className="sos-num">Value</th>
                        <th>Source</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.internal_trace.ledger_calculations.map((k) => (
                        <tr key={`${k.kpi_code}-${k.period_end}`}>
                          <td>{k.kpi_label}</td>
                          <td className="sos-num">
                            <b>{k.value.toLocaleString()}</b> {k.unit}
                          </td>
                          <td style={{ fontSize: 12, color: "var(--arp-ink2)" }}>{k.source_filing_ref}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </aside>
    </div>
  );
}
