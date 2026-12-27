// @vitest-environment jsdom
// What waits and runs, on the rail and on the pages of a workspace (Steffen 2026-12-27): amber when something waits for the person, else
// blue while a run goes.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Rail } from "../src/components/workbench/Rail";
import type { InboxTask } from "../src/lib/inbox";
import { stateProps, workspaceState } from "../src/lib/runningNow";
import type { RunManifest } from "../src/types";

afterEach(cleanup);

const task = (id: string, workspace: string, href: string) => ({ id, workspace, href }) as InboxTask;
const run = (run_type: string, status = "running") => ({ run_type, status }) as RunManifest;
const none = { waiting: 0, running: 0 };

const TASKS = [
  task("values:r1", "Argus View", "#/argus/review/r1"),
  task("run:r2", "Argus View", "#/argus/run/r2"),
  task("ballots:1", "StewardIQ", "#/proxybeacon/research?meeting=m1"),
  task("items:security:r3", "Data Hub", "#/argus/runs?run=r3"),
  task("items:identity:r5", "Data Hub", "#/argus/runs?run=r5"),
  task("action:a1", "Data Hub", "#/dataHub"),
  task("run:r4", "Theme Lab", "#/argus/runs?run=r4"),
];

describe("workspaceState", () => {
  it("counts the tasks and the live runs of one workspace", () => {
    const runs = [run("extraction"), run("extraction", "completed"), run("theme")];
    expect(workspaceState("argus", TASKS, runs)).toEqual({ waiting: 2, running: 1 });
    expect(workspaceState("rdLab", TASKS, runs)).toEqual({ waiting: 1, running: 1 });
    expect(workspaceState("transitionIntel", TASKS, runs)).toEqual(none);
  });

  it("puts each task and run on the page that shows it", () => {
    const runs = [run("extraction"), run("identity")];
    expect(workspaceState("argus", TASKS, runs, "#/argus/review")).toEqual({ waiting: 1, running: 0 });
    expect(workspaceState("argus", TASKS, runs, "#/argus/runs")).toEqual({ waiting: 1, running: 1 });
    expect(workspaceState("argus", TASKS, runs, "#/argus/desk")).toEqual(none);
    expect(workspaceState("stewardiq", TASKS, runs, "#/proxybeacon")).toEqual({ waiting: 1, running: 0 });
    expect(workspaceState("dataHub", TASKS, runs, "#/securityMaster")).toEqual({ waiting: 1, running: 0 });
    expect(workspaceState("dataHub", TASKS, runs, "#/dataHub")).toEqual({ waiting: 1, running: 0 });
    expect(workspaceState("dataHub", TASKS, runs)).toEqual({ waiting: 3, running: 1 });
    expect(workspaceState("rdLab", TASKS, runs, "#/rdLab")).toEqual({ waiting: 1, running: 0 });
  });
});

describe("the colour of a link", () => {
  it("is amber when something waits, also while a run goes, else blue, and the tooltip gives both numbers", () => {
    expect(stateProps({ waiting: 2, running: 1 })).toEqual({ "data-state": "waiting", title: "2 waiting for you, 1 running" });
    expect(stateProps({ waiting: 0, running: 1 })).toEqual({ "data-state": "running", title: "1 running" });
    expect(stateProps(none)).toEqual({ "data-state": undefined, title: undefined });
  });

  it("stands on the workspace in the rail and leaves its name as it is", () => {
    render(<Rail hash="#/home" inbox={2} stateOf={(id) => (id === "argus" ? { waiting: 2, running: 0 } : none)} onSearch={() => {}} panelShown onPanel={() => {}} />);
    const argus = screen.getByRole("link", { name: "Argus View" });
    expect([argus.dataset.state, argus.title]).toEqual(["waiting", "2 waiting for you"]);
    expect(screen.getByRole("link", { name: "Data Hub" }).dataset.state).toBeUndefined();
  });
});
