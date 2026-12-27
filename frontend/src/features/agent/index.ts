import { lazy } from "react";

export const Agent = lazy(() => import("../../pages/Agent").then((x) => ({ default: x.Agent })));
export const RunHistory = lazy(() => import("../../pages/RunHistory").then((x) => ({ default: x.RunHistory })));
