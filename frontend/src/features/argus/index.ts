import { lazy } from "react";

export const ArgusFlow = lazy(() => import("../../pages/ArgusFlow").then((x) => ({ default: x.ArgusFlow })));
export const ArgusReview = lazy(() => import("../../pages/ArgusReview").then((x) => ({ default: x.ArgusReview })));
export { ArgusNew, openNewFlow } from "../../pages/ArgusStart";
export const ArgusView = lazy(() => import("../../pages/ArgusView").then((x) => ({ default: x.ArgusView })));
export const ArgusRunPage = lazy(() => import("../../pages/ArgusRunPage").then((x) => ({ default: x.ArgusRunPage })));
export const DeskStart = lazy(() => import("../../pages/desk/DeskStart").then((x) => ({ default: x.DeskStart })));
export const DeskChat = lazy(() => import("../../pages/desk/DeskChat").then((x) => ({ default: x.DeskChat })));
export const ArgusLedger = lazy(() => import("../../pages/ArgusLedger").then((x) => ({ default: x.ArgusLedger })));
export const ArgusSettings = lazy(() => import("../../pages/ArgusSettings").then((x) => ({ default: x.ArgusSettings })));
export const RatingsRoute = lazy(() => import("../../pages/Ratings").then((x) => ({ default: x.RatingsRoute })));
export const ArgusInspector = lazy(() => import("../../pages/ArgusInspector").then((x) => ({ default: x.ArgusInspector })));
export const ArgusGlasbox = lazy(() => import("../../pages/ArgusGlasbox").then((x) => ({ default: x.ArgusGlasbox })));
export const ArgusRunSuggestions = lazy(() => import("../../pages/ArgusRunSuggestions").then((x) => ({ default: x.ArgusRunSuggestions })));
export const ArgusProject = lazy(() => import("../../pages/ArgusProject").then((x) => ({ default: x.ArgusProject })));
