// Legal entity and style of a portfolio (spec portfolios-workspace, decision 6): the tags `entity:<name>` and `style:<style>`.
import type { PortfolioSummary as PortfolioRef } from "../../../types";

export type Style = "active" | "passive";
export const STYLES: { id: Style; label: string }[] = [{ id: "active", label: "Active" }, { id: "passive", label: "Passive" }];

/** The filter value and the group of the portfolios without the label. */
export const NOT_SET = "Not set";

export const styleLabel = (style: string | null) => STYLES.find((s) => s.id === style)?.label ?? null;

const tagValue = (portfolio: PortfolioRef, key: string) =>
  portfolio.tags?.find((tag) => tag.startsWith(`${key}:`))?.slice(key.length + 1) ?? null;

export const legalEntityOf = (portfolio: PortfolioRef) => tagValue(portfolio, "entity");
export const styleOf = (portfolio: PortfolioRef) => tagValue(portfolio, "style");
