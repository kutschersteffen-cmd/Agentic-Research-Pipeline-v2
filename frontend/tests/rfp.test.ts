import assert from "node:assert/strict";
import { test } from "node:test";
import { changeRequest, shownRequest, waitingRfps, withNumbers } from "../src/lib/rfp.ts";

const questions = [{ id: 41 }, { id: 42 }, { id: 2 }];

test("shows the page's number for an id of the API, and leaves an unknown one", () => {
  assert.equal(withNumbers("Changed: Q42, Q2. Not Q99.", questions), "Changed: Q2, Q3. Not Q99.");
});

const note = (text: string, ...notes: string[]) => `${text}\n(Note from the page: ${notes.join("; ")}.)`;
const onScreen = "the question on screen has the id 42";

test("sends the person's words unchanged, about the open question unless they may be about others", () => {
  assert.equal(changeRequest("make it shorter", questions, 42), "Q42: make it shorter");
  assert.equal(changeRequest("make it shorter", questions, null), "make it shorter");
  assert.equal(changeRequest("copy Q1 into q3", questions, 42),
    note("copy Q1 into q3", "if Q1 means a question of this RFP, its id is 41", "if Q3 means a question of this RFP, its id is 2", onScreen));
  assert.equal(changeRequest("Use the Q3 voting figures", questions, 42), note("Use the Q3 voting figures", "if Q3 means a question of this RFP, its id is 2", onScreen));
  assert.equal(changeRequest("Use the Q4 of 2026", questions, 42), "Q42: Use the Q4 of 2026"); // this RFP has no fourth question
  for (const t of ["make every ESG answer shorter", "Mention all funds in the answer", "Explain each step in the answer"]) assert.equal(changeRequest(t, questions, 42), note(t, onScreen));
});

test("shows a sent request as it was written", () => {
  for (const t of ["Compare Q3 with Q4 2026", "make every answer shorter", "copy Q1 into Q3"]) assert.equal(shownRequest(changeRequest(t, questions, 42), questions), t);
  assert.equal(shownRequest(changeRequest("use Q4 2026", questions, 42), questions), "Q2: use Q4 2026");
});

test("a quarter in ARP's words is no question", () => {
  for (const t of ["Q3 2026", "Q3/26", "Q3 '26", "2026 Q3", "2026-Q3", "Q3 results"]) assert.equal(withNumbers(`Q3 now names ${t}.`, [{ id: 9 }, { id: 3 }]), `Q2 now names ${t}.`);
});

test("an RFP waits for the person while answers are undecided and ARP is not drafting", () => {
  const p = (id: number, run_status: string, decided_count: number, question_count = 3) => ({ id, investor: `Fund ${id}`, run_status, question_count, decided_count });
  assert.deepEqual(waitingRfps([p(1, "drafting", 0), p(2, "done", 3), p(3, "done", 1), p(4, "failed", 2), p(5, "done", 0, 0)]), [
    { key: "refine:rfp/3", title: "Fund 3", what: "Decide 2 RFP answers", href: "#/agent?mode=rfp&project=3" },
    { key: "refine:rfp/4", title: "Fund 4", what: "Decide 1 RFP answer", href: "#/agent?mode=rfp&project=4" },
  ]);
});
