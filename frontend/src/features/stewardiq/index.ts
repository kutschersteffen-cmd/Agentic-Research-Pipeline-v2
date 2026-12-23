import { lazy } from "react";

export const StewardWorkflow = lazy(() => import("../../pages/StewardWorkflow").then((x) => ({ default: x.StewardWorkflow })));
export const Engagements = lazy(() => import("./engagements/Engagements").then((x) => ({ default: x.Engagements })));
export const ReportBuilder = lazy(() => import("../../pages/ReportBuilder").then((x) => ({ default: x.ReportBuilder })));
export const StandardReports = lazy(() => import("./reports/StandardReports").then((x) => ({ default: x.StandardReports })));
export const RfpAnswers = lazy(() => import("../../pages/RfpAnswers").then((x) => ({ default: x.RfpAnswers })));
export const Issuer360 = lazy(() => import("./Issuer360").then((x) => ({ default: x.Issuer360 })));
export const ProxyBeacon = lazy(() => import("./proxybeacon/ProxyBeacon").then((x) => ({ default: x.ProxyBeacon })));
export const WhatIf = lazy(() => import("./proxybeacon/WhatIf").then((x) => ({ default: x.WhatIf })));
export const DeskToday = lazy(() => import("./desk/TodayPage").then((x) => ({ default: x.TodayPage })));
export const DeskLogContact = lazy(() => import("./desk/LogContactPage").then((x) => ({ default: x.LogContactPage })));
export const EngagementCompanies = lazy(() => import("./desk/CompaniesPage").then((x) => ({ default: x.CompaniesPage })));
export const EngagementCaseStudies = lazy(() => import("./case_studies/CaseStudiesPage").then((x) => ({ default: x.CaseStudiesPage })));
export const EngagementFigures = lazy(() => import("./desk/figures/FiguresPage").then((x) => ({ default: x.FiguresPage })));
export const DeskStandards = lazy(() => import("./desk/StandardsPage").then((x) => ({ default: x.StandardsPage })));
export const DeskTracker = lazy(() => import("./desk/TrackerPage").then((x) => ({ default: x.TrackerPage })));
export const DeskSettings = lazy(() => import("./desk/SettingsPage").then((x) => ({ default: x.SettingsPage })));
export const DeskReports = lazy(() => import("./desk/reports/ReportsPage").then((x) => ({ default: x.ReportsPage })));
