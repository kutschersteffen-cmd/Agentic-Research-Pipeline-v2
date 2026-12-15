import { lazy } from "react";

export const TransitionBarrierAssessment = lazy(() => import("../../pages/TransitionBarrierAssessment").then((x) => ({ default: x.TransitionBarrierAssessment })));
export const TransitionWorkbench = lazy(() => import("../../pages/transition/TransitionWorkbench").then((x) => ({ default: x.TransitionWorkbench })));
export const Portfolios = lazy(() => import("../../pages/portfolios/Portfolios").then((x) => ({ default: x.Portfolios })));
export const PortfolioPage = lazy(() => import("../../pages/portfolios/PortfolioPage").then((x) => ({ default: x.PortfolioPage })));
export const PortfolioRiskMonitoringTool = lazy(() => import("../../pages/PortfolioRiskMonitoringTool").then((x) => ({ default: x.PortfolioRiskMonitoringTool })));
