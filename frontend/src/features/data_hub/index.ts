import { lazy } from "react";

export const SecurityMaster = lazy(() => import("./master/SecurityMasterPage").then((x) => ({ default: x.SecurityMasterPage })));
export const DataHubOverview = lazy(() => import("./hub/OverviewPage").then((x) => ({ default: x.OverviewPage })));
export const Feeds = lazy(() => import("./hub/Feeds").then((x) => ({ default: x.Feeds })));
export const DataLibrary = lazy(() => import("./library/Library").then((x) => ({ default: x.Library })));
export const ParsedDocuments = lazy(() => import("../../pages/DataLibrary").then((x) => ({ default: x.DataLibrary }))); // `#/argus/docs`
export const Company = lazy(() => import("../../pages/Company").then((x) => ({ default: x.Company })));
export const CompaniesPage = lazy(() => import("./companies/CompaniesPage").then((x) => ({ default: x.CompaniesPage })));
export const CompanyPage = lazy(() => import("./companies/CompanyPage").then((x) => ({ default: x.CompanyPage })));
export const ContactPage = lazy(() => import("./companies/ContactPage").then((x) => ({ default: x.ContactPage })));
export const ReleasePage = lazy(() => import("./release/ReleasePage").then((x) => ({ default: x.ReleasePage })));
export { companyTabOf } from "./companies/companyTabs";
export { CompaniesListPane } from "./companies/CompaniesListPane";
export const PortfolioListPage = lazy(() => import("./portfolios/PortfolioListPage").then((x) => ({ default: x.PortfolioListPage })));
export const AnalyticsPage = lazy(() => import("./portfolios/AnalyticsPage").then((x) => ({ default: x.AnalyticsPage })));
export { VIEWS as PORTFOLIO_VIEWS } from "./portfolios/views";
export const AlertsPage = lazy(() => import("./portfolios/AlertsPage").then((x) => ({ default: x.AlertsPage })));
export { DataHubPane } from "./hub/DataHubPane";
