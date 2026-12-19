import { lazy } from "react";

export const ThemeBuilder = lazy(() => import("../../pages/ThemeBuilder").then((x) => ({ default: x.ThemeBuilder })));
export const AuthorityTaxonomyRun = lazy(() => import("../../pages/AuthorityTaxonomyRun").then((x) => ({ default: x.AuthorityTaxonomyRun })));
export const TaxonomyLibrary = lazy(() => import("../../pages/TaxonomyLibrary").then((x) => ({ default: x.TaxonomyLibrary })));
export const TaxonomyStepper = lazy(() => import("../../pages/TaxonomyStepper").then((x) => ({ default: x.TaxonomyStepper })));
export const EmergingThemesDetector = lazy(() => import("../../pages/EmergingThemesDetector").then((x) => ({ default: x.EmergingThemesDetector })));
export const DesignStrategy = lazy(() => import("../../pages/DesignStrategy").then((x) => ({ default: x.DesignStrategy })));
export const ThemeDossiers = lazy(() => import("../../pages/ThemeDossiers").then((x) => ({ default: x.ThemeDossiers })));
export const ValueChainExplorer = lazy(() => import("../../pages/value-chain/ValueChainExplorer").then((x) => ({ default: x.ValueChainExplorer })));
export const ThemeGraph = lazy(() => import("../../pages/ThemeGraph").then((x) => ({ default: x.ThemeGraph })));
export const Drivers = lazy(() => import("../../pages/Drivers").then((x) => ({ default: x.Drivers })));
export const DriverPage = lazy(() => import("../../pages/DriverPage").then((x) => ({ default: x.DriverPage })));
export const ThemeLab = lazy(() => import("../../pages/ThemeLab").then((x) => ({ default: x.ThemeLab })));
export const ThemeNew = lazy(() => import("../../pages/ThemeNew").then((x) => ({ default: x.ThemeNew })));
export const ThemeLabResearch = lazy(() => import("../../pages/ThemeLabResearch").then((x) => ({ default: x.ThemeLabResearch })));
export const MatchRun = lazy(() => import("../../pages/MatchCompanies").then((x) => ({ default: x.MatchRun })));
export const MatchReview = lazy(() => import("../../pages/MatchCompanies").then((x) => ({ default: x.MatchReview })));
