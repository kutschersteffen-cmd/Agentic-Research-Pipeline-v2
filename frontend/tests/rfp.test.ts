import assert from "node:assert/strict";
import { test } from "node:test";
import { changeRequest, withNumbers } from "../src/lib/rfp.ts";

const questions = [{ id: 41 }, { id: 42 }, { id: 2 }];

test("shows the page's number for an id of the API, and leaves an unknown one", () => {
  assert.equal(withNumbers("Changed: Q42, Q2. Not Q99.", questions), "Changed: Q2, Q3. Not Q99.");
});

test("sends a request about the open question unless it names others or speaks of all", () => {
  assert.equal(changeRequest("make it shorter", questions, 42), "Q42: make it shorter");
  assert.equal(changeRequest("copy Q1 into Q3", questions, 42), "copy Q41 into Q2");
  assert.equal(changeRequest("make every ESG answer shorter", questions, 42), "make every ESG answer shorter");
  assert.equal(changeRequest("make it shorter", questions, null), "make it shorter");
});
