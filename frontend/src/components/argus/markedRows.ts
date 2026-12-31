import { createContext } from "react";

/** The ids of the rows of the profile form that a screen marks, with the words of the mark: a theme says "Changed for this theme" at what differs from its profile. */
export const MarkedRows = createContext<{ ids: ReadonlySet<string>; text: string }>({ ids: new Set(), text: "" });
