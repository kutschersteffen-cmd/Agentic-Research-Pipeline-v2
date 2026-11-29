import { lazy } from "react";

export { ArgusFlow } from "../../pages/ArgusFlow";
export { ArgusNew, ArgusStart, openNewFlow } from "../../pages/ArgusStart";
export const ArgusWalkthrough = lazy(() => import("../../pages/ArgusWalkthrough").then((x) => ({ default: x.ArgusWalkthrough })));
export const DeskStart = lazy(() => import("../../pages/desk/DeskStart").then((x) => ({ default: x.DeskStart })));
export const DeskChat = lazy(() => import("../../pages/desk/DeskChat").then((x) => ({ default: x.DeskChat })));
