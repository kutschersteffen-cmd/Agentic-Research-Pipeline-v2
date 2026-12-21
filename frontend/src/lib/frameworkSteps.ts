// The six steps of a framework draft (Design Studio, spec workbench-shell 3.6). The step is in the address, so the left pane's
// stepper and the builder read the same place: `#/transition/frameworks/<id>` is step 1, `.../<id>/<n>` is step n.

export const FRAMEWORK_STEPS = ["Theme", "Schema", "Barriers", "Scoring", "Rules", "Ratify and publish"] as const;

/** The framework's address (no `#`), at a 0-based step; the first step has no suffix. */
export const frameworkPath = (id: string | null, step = 0) => `/transition/frameworks/${id ?? "new"}${step > 0 ? `/${step + 1}` : ""}`;

/** The 0-based step an address names (`/transition/frameworks/<id>/<n>`); null when it names none. */
export function frameworkStepIn(path: string): number | null {
  const n = Number(/^\/?transition\/frameworks\/[^/]+\/(\d+)\/?$/.exec(path.replace(/^#/, ""))?.[1]);
  return Number.isInteger(n) && n >= 1 && n <= FRAMEWORK_STEPS.length ? n - 1 : null;
}

/** The framework id in a Design Studio address, or "new" for an unsaved draft; null off the builder. */
export function frameworkIdIn(path: string): string | null {
  const id = /^#?\/?transition\/frameworks\/([^/]+)/.exec(path)?.[1];
  return id ? decodeURIComponent(id) : null;
}
