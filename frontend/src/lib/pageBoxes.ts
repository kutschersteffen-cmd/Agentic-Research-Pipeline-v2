import type { PageBox } from "../types";

/** Whether two boxes stand in the same line of the page. */
export const sameLine = (a: PageBox, b: PageBox): boolean => a.t < b.b && b.t < a.b;

export const overlaps = (a: PageBox, b: PageBox): boolean => sameLine(a, b) && a.l < b.r && b.l < a.r;
