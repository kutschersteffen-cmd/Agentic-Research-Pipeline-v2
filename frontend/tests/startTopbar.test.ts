import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The top bar became the sidebar (spec app-layout-linear, slice 1), and the sidebar became the rail (spec research-workbench,
// slice 1): what these rows guarded about the bar now holds for the Rail. Rows about the sidebar's drawer and its keys went with it.
const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf8");
const bar = () => read("../src/components/workbench/Rail.tsx");

test("sp_ac3b_search_is_named_with_its_shortcut", () => {
  assert.match(read("../src/features/agent/AgentList.tsx"), /Search<kbd aria-hidden="true">Ctrl K<\/kbd>/); // in the left pane of Agent ARP
  assert.ok(!bar().includes("onSearch")); // Agent ARP is the one entry of the rail
});
test("sp_ac5_same_badge_source", () => {
  // One count: the rail's Inbox count is the number of tasks the Inbox lists under `For you`, from the same read.
  assert.ok(read("../src/App.tsx").includes("useInboxCount()"), "App");
  assert.ok(read("../src/lib/useInbox.ts").includes("useQuery(inboxQuery)"), "useInbox");
  assert.ok(read("../src/pages/Inbox.tsx").includes("useQuery(inboxQuery)"), "Inbox");
  assert.match(read("../src/App.tsx"), /<Rail\b[^>]*inbox=\{inboxCount/);
});
test("wc_badge_not_from_review_count", () => {
  assert.ok(!read("../src/App.tsx").includes("review_count"));
});
test("pr1_rail_replaces_top_bar_sidebar_and_workspace_row", () => {
  const app = read("../src/App.tsx");
  assert.match(app, /<Rail\b/);
  for (const gone of ["AppTopbar", "WorkspaceRow", "app-shell-start", "AppSidebar", "StatusLine"]) assert.ok(!app.includes(gone), gone);
});

// There is no bar over the page: sticky page parts need no offset (the phone's rail sits under the page).
test("pr1_sticky_parts_need_no_offset", () => {
  const css = read("../src/index.css");
  const shell = read("../src/styles/workbench.css");
  assert.match(css, /--topbar-h: 0px;/);
  assert.match(css, /\.source-panel \{[^}]*top: calc\(var\(--topbar-h\) \+ 12px\);/);
  assert.ok(!/--topbar-h: 52px/.test(shell));
});

// Review fix: no message sends people to the sidebar, which is gone.
test("pr1_messages_point_at_the_rail_account", () => {
  for (const f of ["../src/lib/reviewer.ts", "../src/features/stewardiq/review/StewardReviewQueue.tsx"]) assert.ok(!/(in|of) the sidebar/.test(read(f)), f);
  assert.match(read("../src/lib/reviewer.ts"), /SIGN_IN_REQUIRED = "[^"]*under Account on the left rail/);
});
