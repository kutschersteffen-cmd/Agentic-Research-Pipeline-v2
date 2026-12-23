import { lazy } from "react";

export const EmergingThemesDetector = lazy(() => import("../../pages/EmergingThemesDetector").then((x) => ({ default: x.EmergingThemesDetector })));
export const Drivers = lazy(() => import("../../pages/Drivers").then((x) => ({ default: x.Drivers })));
export const DriverPage = lazy(() => import("../../pages/DriverPage").then((x) => ({ default: x.DriverPage })));
export const ThemeLab = lazy(() => import("../../pages/theme-builder/ThemeLab").then((x) => ({ default: x.ThemeLab })));
