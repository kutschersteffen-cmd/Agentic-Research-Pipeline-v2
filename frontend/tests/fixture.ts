import { existsSync } from "node:fs";

/** The address of a file of the repository. Walks up from here: mutation testing runs the tests from a sandbox copy of frontend/. */
export const fixture = (rel: string): URL => {
  for (let dir = new URL(".", import.meta.url); dir.pathname !== "/"; dir = new URL("..", dir)) {
    if (existsSync(new URL(rel, dir))) return new URL(rel, dir);
  }
  throw new Error(`fixture not found: ${rel}`);
};
