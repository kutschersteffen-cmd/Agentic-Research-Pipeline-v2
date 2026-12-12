import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActorKey, apiRequest } from "../../api/typedClient";

interface SavedUniverse {
  id: string;
  name: string;
  description: string;
  rules: Record<string, unknown>;
  issuer_ids: string[];
  issuer_count: number;
  created_by: string;
}

interface UniverseEvalRow {
  issuer_id: string;
  name: string;
  ticker: string;
  sector: string;
  consolidated_aum_usd: number;
  carbon_intensity: number;
  transition_plan_score: number;
  financed_emissions_tco2e: number;
  contentious_resolutions: number;
  member_of_universes?: string[];
}

interface UniverseEvalResponse {
  matched_count?: number;
  merged_count?: number;
  selected_aum_usd: number;
  aum_coverage_pct: number;
  selected_financed_emissions_tco2e: number;
  financed_emissions_coverage_pct: number;
  universe_names?: string[];
  issuers: UniverseEvalRow[];
}

const fmtM = (n: number) => `$${(n / 1_000_000).toFixed(1)}M`;

export function ThematicUniverseBuilder({ actor }: { actor: ActorKey }) {
  const [uniName, setUniName] = useState("60% Financed Emissions Priority Set");
  const [uniDesc, setUniDesc] = useState("Top emitters covering at least 60% of selected portfolio financed emissions.");
  const [portfolios, setPortfolios] = useState<string[]>(["GLOBAL_CORE_EQ", "IG_CREDIT_OPP"]);
  const [sector, setSector] = useState("");
  const [minAumM, setMinAumM] = useState(0);
  const [minWaci, setMinWaci] = useState(0);
  const [maxTp, setMaxTp] = useState(100);
  const [minContentious, setMinContentious] = useState(0);
  const [useFeTarget, setUseFeTarget] = useState(true);
  const [targetFePct, setTargetFePct] = useState(60);

  const [selectedUniIds, setSelectedUniIds] = useState<string[]>([]);
  const [mergeMode, setMergeMode] = useState<"UNION" | "INTERSECTION">("UNION");

  const qc = useQueryClient();

  const savedQ = useQuery({
    queryKey: ["saved-universes"],
    queryFn: () => apiRequest<SavedUniverse[]>("/v1/engagements/universes", {}, actor),
  });

  const activeUniIds =
    selectedUniIds.length > 0 ? selectedUniIds : (savedQ.data ?? []).map((u) => u.id);

  const previewQ = useQuery({
    queryKey: [
      "universe-preview",
      portfolios,
      sector,
      minAumM,
      minWaci,
      maxTp,
      minContentious,
      useFeTarget,
      targetFePct,
    ],
    queryFn: () =>
      apiRequest<UniverseEvalResponse>(
        "/v1/engagements/universes/preview",
        {
          method: "POST",
          body: JSON.stringify({
            portfolios: portfolios.length > 0 ? portfolios : null,
            sector: sector || null,
            min_aum_m: minAumM,
            min_carbon_intensity: minWaci,
            max_transition_score: maxTp,
            min_contentious_resolutions: minContentious,
            target_financed_emissions_pct: useFeTarget ? targetFePct : null,
          }),
        },
        actor
      ),
  });

  const mergeQ = useQuery({
    queryKey: ["universe-merge", activeUniIds, mergeMode, portfolios],
    enabled: activeUniIds.length > 0,
    queryFn: () =>
      apiRequest<UniverseEvalResponse>(
        "/v1/engagements/universes/merge",
        {
          method: "POST",
          body: JSON.stringify({
            universe_ids: activeUniIds,
            mode: mergeMode,
            portfolios: portfolios.length > 0 ? portfolios : null,
          }),
        },
        actor
      ),
  });

  const saveUni = useMutation({
    mutationFn: () =>
      apiRequest<SavedUniverse>(
        "/v1/engagements/universes",
        {
          method: "POST",
          body: JSON.stringify({
            name: uniName,
            description: uniDesc,
            rules: {
              portfolios: portfolios.length > 0 ? portfolios : null,
              sector: sector || null,
              min_aum_m: minAumM,
              min_carbon_intensity: minWaci,
              max_transition_score: maxTp,
              min_contentious_resolutions: minContentious,
              target_financed_emissions_pct: useFeTarget ? targetFePct : null,
            },
          }),
        },
        actor
      ),
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ["saved-universes"] });
      setSelectedUniIds((prev) => Array.from(new Set([...prev, created.id])));
    },
  });

  const togglePortfolio = (pid: string) =>
    setPortfolios((prev) => (prev.includes(pid) ? prev.filter((x) => x !== pid) : [...prev, pid]));

  const toggleUni = (id: string) => {
    const base = selectedUniIds.length > 0 ? selectedUniIds : (savedQ.data ?? []).map((u) => u.id);
    setSelectedUniIds(base.includes(id) ? base.filter((x) => x !== id) : [...base, id]);
  };

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(320px, 390px) minmax(0, 1fr)", gap: 0, alignItems: "start" }}>
      {/* Left Pane: Define & Store Thematic Universes */}
      <div className="sos-master">
        <div className="sos-section">
          <h3 className="sos-section-title">Define thematic universe</h3>
          <div style={{ display: "grid", gap: 10, fontSize: 13 }}>
            <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
              {[
                ["GLOBAL_CORE_EQ", "Global Core Equity"],
                ["IG_CREDIT_OPP", "IG Credit Fund"],
              ].map(([pid, label]) => (
                <label key={pid} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <input
                    type="checkbox"
                    checked={portfolios.includes(pid)}
                    onChange={() => togglePortfolio(pid)}
                  />
                  {label}
                </label>
              ))}
            </div>

            <select className="sos-select" value={sector} onChange={(e) => setSector(e.target.value)}>
              <option value="">All sectors</option>
              <option value="Energy">Energy</option>
              <option value="Utilities">Utilities</option>
              <option value="Materials">Materials</option>
              <option value="Industrials">Industrials</option>
              <option value="Financials">Financials</option>
              <option value="Information Technology">Information Technology</option>
              <option value="Consumer Discretionary">Consumer Discretionary</option>
              <option value="Consumer Staples">Consumer Staples</option>
              <option value="Communication Services">Communication Services</option>
              <option value="Health Care">Health Care</option>
            </select>

            <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <input
                type="checkbox"
                checked={useFeTarget}
                onChange={(e) => setUseFeTarget(e.target.checked)}
              />
              <span>
                Cover <b style={{ fontFamily: "var(--font-mono)" }}>&ge; {targetFePct}%</b> of financed emissions
              </span>
            </label>
            {useFeTarget && (
              <input
                type="range"
                min={20}
                max={95}
                step={5}
                value={targetFePct}
                onChange={(e) => setTargetFePct(Number(e.target.value))}
              />
            )}

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <label>
                Min AUM: <b style={{ fontFamily: "var(--font-mono)" }}>${minAumM}M</b>
                <input type="range" min={0} max={250} step={25} value={minAumM} onChange={(e) => setMinAumM(Number(e.target.value))} style={{ width: "100%" }} />
              </label>
              <label>
                Min WACI: <b style={{ fontFamily: "var(--font-mono)" }}>{minWaci}</b>
                <input type="range" min={0} max={500} step={25} value={minWaci} onChange={(e) => setMinWaci(Number(e.target.value))} style={{ width: "100%" }} />
              </label>
              <label>
                Max transition: <b style={{ fontFamily: "var(--font-mono)" }}>{maxTp}</b>
                <input type="range" min={30} max={100} step={5} value={maxTp} onChange={(e) => setMaxTp(Number(e.target.value))} style={{ width: "100%" }} />
              </label>
              <label>
                Min proxy flags: <b style={{ fontFamily: "var(--font-mono)" }}>{minContentious}</b>
                <input type="range" min={0} max={3} step={1} value={minContentious} onChange={(e) => setMinContentious(Number(e.target.value))} style={{ width: "100%" }} />
              </label>
            </div>

            {previewQ.data && (
              <div style={{ padding: "8px 0", borderTop: "1px solid var(--arp-line)", fontSize: 12.5, color: "var(--arp-ink2)" }}>
                Preview: <b style={{ color: "var(--arp-ink)" }}>{previewQ.data.matched_count}</b> issuers ·{" "}
                <b style={{ color: "var(--arp-amber)" }}>{previewQ.data.financed_emissions_coverage_pct}%</b> financed emissions ·{" "}
                <b>{previewQ.data.aum_coverage_pct}%</b> AUM
              </div>
            )}

            <input
              className="sos-input"
              value={uniName}
              onChange={(e) => setUniName(e.target.value)}
              placeholder="Universe name"
            />
            <input
              className="sos-input"
              value={uniDesc}
              onChange={(e) => setUniDesc(e.target.value)}
              placeholder="Selection rationale"
            />
            <button className="sos-btn-primary" onClick={() => saveUni.mutate()}>
              Save thematic universe
            </button>
          </div>
        </div>

        <div className="sos-section">
          <h3 className="sos-section-title">Saved universes ({savedQ.data?.length ?? 0})</h3>
          <div style={{ display: "grid", gap: 4 }}>
            {(savedQ.data ?? []).map((u) => (
              <label
                key={u.id}
                className={`sos-list-row ${activeUniIds.includes(u.id) ? "selected" : ""}`}
                style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}
              >
                <span style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={activeUniIds.includes(u.id)}
                    onChange={() => toggleUni(u.id)}
                    style={{ marginTop: 3 }}
                  />
                  <span>
                    <div style={{ fontWeight: 500, fontSize: 13 }}>{u.name}</div>
                    <div className="sos-sub" style={{ fontSize: 11.5 }}>{u.description}</div>
                  </span>
                </span>
                <span className="sos-label">{u.issuer_count}</span>
              </label>
            ))}
          </div>
        </div>
      </div>

      {/* Right Pane: Live Merged Set */}
      <div className="sos-detail">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>Merged thematic set</h3>
            <div className="sos-sub" style={{ fontSize: 12.5 }}>
              {(mergeQ.data?.universe_names ?? []).join(mergeMode === "UNION" ? " ∪ " : " ∩ ") || "Select saved universes"}
            </div>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              className={mergeMode === "UNION" ? "sos-btn-primary" : "sos-btn-ghost"}
              onClick={() => setMergeMode("UNION")}
            >
              Union (A ∪ B)
            </button>
            <button
              className={mergeMode === "INTERSECTION" ? "sos-btn-primary" : "sos-btn-ghost"}
              onClick={() => setMergeMode("INTERSECTION")}
            >
              Intersection (A ∩ B)
            </button>
          </div>
        </div>

        {mergeQ.data && (
          <div className="sos-stat-strip">
            <span className="sos-stat">
              <b>{mergeQ.data.merged_count}</b> merged issuers
            </span>
            <span className="sos-stat">
              <b>{fmtM(mergeQ.data.selected_aum_usd)}</b> ({mergeQ.data.aum_coverage_pct}% AUM)
            </span>
            <span className="sos-stat sos-stat-amber">
              <b>{mergeQ.data.financed_emissions_coverage_pct}%</b> financed emissions ({mergeQ.data.selected_financed_emissions_tco2e.toLocaleString()} tCO2e)
            </span>
          </div>
        )}

        <div className="sos-table-wrap">
          <table className="sos-table">
            <thead>
              <tr>
                <th>Company</th>
                <th>Sector</th>
                <th className="sos-num">Exposure</th>
                <th className="sos-num">Financed Emissions</th>
                <th className="sos-num">WACI</th>
                <th>Thematic Sets</th>
              </tr>
            </thead>
            <tbody>
              {(mergeQ.data?.issuers ?? []).map((r) => (
                <tr key={r.issuer_id}>
                  <td style={{ fontWeight: 500 }}>
                    <span style={{ fontFamily: "var(--font-mono)", color: "var(--arp-teal)" }}>
                      {r.ticker}
                    </span>{" "}
                    {r.name}
                  </td>
                  <td style={{ color: "var(--arp-ink2)" }}>{r.sector}</td>
                  <td className="sos-num">{fmtM(r.consolidated_aum_usd)}</td>
                  <td className="sos-num">
                    <b>{r.financed_emissions_tco2e.toLocaleString()}</b> tCO2e
                  </td>
                  <td className="sos-num">{r.carbon_intensity}</td>
                  <td style={{ fontSize: 12, color: "var(--arp-ink2)" }}>
                    {(r.member_of_universes ?? []).join(" · ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
