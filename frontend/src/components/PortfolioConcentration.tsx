import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { errorDetail } from "../lib/themeLayers";
import { portfoliosQuery } from "../features/data_hub/portfolios/queries";
import { ThemeConcentrationPanel } from "./ThemeConcentrationPanel";

/** Cross-theme concentration of one portfolio: its held companies and what the newest theme runs say about them (review finding S3-09). */
export function PortfolioConcentration() {
  const portfolios = useQuery(portfoliosQuery);
  const [picked, setPicked] = useState("");
  const id = picked || portfolios.data?.[0]?.portfolio_id || "";
  const inputs = useQuery({
    queryKey: ["rd-lab-portfolio-concentration", id],
    enabled: Boolean(id),
    retry: false,
    queryFn: async () =>
      unwrap(await typedApi.GET("/api/rd-lab/portfolio-concentration/{portfolio_id}", { params: { path: { portfolio_id: id } } })),
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {(portfolios.data?.length ?? 0) > 1 && (
        <label className="tl-pd-field-col">
          <span className="tl-pd-field-label">Portfolio</span>
          <select aria-label="Portfolio" className="tl-pd-input" value={id} onChange={(e) => setPicked(e.target.value)}>
            {portfolios.data?.map((p) => (
              <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>
            ))}
          </select>
        </label>
      )}
      {inputs.isError ? (
        <p role="alert">{`Could not read the portfolio's holdings: ${errorDetail(inputs.error)}`}</p>
      ) : (
        <ThemeConcentrationPanel portfolioName={inputs.data?.portfolio_name} holdings={inputs.data?.holdings} exposures={inputs.data?.exposures.map((e) => ({ ...e, exposure_pct: e.exposure_pct ?? null }))} />
      )}
    </div>
  );
}
