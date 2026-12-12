/** The overlays open now, oldest first: Esc closes only the last one opened (spec app-a1b-layout). */
let open: string[] = [];
export const pushOverlay = (name: string) => { open = [...open.filter((n) => n !== name), name]; };
export const dropOverlay = (name: string) => { open = open.filter((n) => n !== name); };
export const topOverlay = () => open.at(-1);
