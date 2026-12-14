import { lazy } from "react";

export const StewardWorkflow = lazy(() => import("../../pages/StewardWorkflow").then((x) => ({ default: x.StewardWorkflow })));
export const EngagementDashboard = lazy(() => import("../../pages/EngagementDashboard").then((x) => ({ default: x.EngagementDashboard })));
export const ReportBuilder = lazy(() => import("../../pages/ReportBuilder").then((x) => ({ default: x.ReportBuilder })));
export const RfpAnswers = lazy(() => import("../../pages/RfpAnswers").then((x) => ({ default: x.RfpAnswers })));
export const SelectionWorkbench = lazy(() => import("./SelectionWorkbench").then((x) => ({ default: x.SelectionWorkbench })));
export const Issuer360 = lazy(() => import("./Issuer360").then((x) => ({ default: x.Issuer360 })));
export const ProxyBeacon = lazy(() => import("./proxybeacon/ProxyBeacon").then((x) => ({ default: x.ProxyBeacon })));
export const WhatIf = lazy(() => import("./proxybeacon/WhatIf").then((x) => ({ default: x.WhatIf })));
