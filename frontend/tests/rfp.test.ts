import assert from "node:assert/strict";
import { test } from "node:test";
import { changeRequest, withNumbers } from "../src/lib/rfp.ts";

const questions = [{ id: 41 }, { id: 42 }, { id: 2 }];

test("shows the page's number for an id of the API, and leaves an unknown one", () => {
  assert.equal(withNumbers("Changed: Q42, Q2. Not Q99.", questions), "Changed: Q2, Q3. Not Q99.");
});

test("sends a request about the open question unless it names others or speaks of all", () => {
  assert.equal(changeRequest("make it shorter", questions, 42), "Q42: make it shorter");
  assert.equal(changeRequest("copy Q1 into Q3", questions, 42), "copy Q41 into Q2 (Q42 is open on screen)");
  assert.equal(changeRequest("make Q2 shorter", questions, 42), "make Q42 shorter");
  assert.equal(changeRequest("make every ESG answer shorter", questions, 42), "make every ESG answer shorter");
  assert.equal(changeRequest("make it shorter", questions, null), "make it shorter");
});

test("a quarter is no question, in what a person wrote and in what ARP answers", () => {
  const many = Array.from({ length: 6 }, (_, i) => ({ id: 15 + i }));
  assert.equal(changeRequest("Use the Q3 2026 figures", many, 20), "Q20: Use the Q3 2026 figures");
  for (const t of ["Q3/26", "Q3 '26", "2026 Q3", "2026-Q3", "Q3 results", "Q1-2026"]) assert.equal(changeRequest(`Use ${t}`, many, 20), `Q20: Use ${t}`);
  assert.equal(changeRequest("Copy Q3 and Q4", many, 20), "Copy Q17 and Q18 (Q20 is open on screen)");
  assert.equal(withNumbers("Q3 now names the Q3 2026 figures.", [{ id: 9 }, { id: 3 }]), "Q2 now names the Q3 2026 figures.");
});

test("only a request about all answers leaves the open question", () => {
  for (const t of ["Name all the companies", "Mention every fund", "Say what each vote was about"]) assert.equal(changeRequest(t, questions, 42), `Q42: ${t}`);
  for (const t of ["Make all answers shorter", "Shorten every answer", "Make them all shorter", "Translate all of them", "Leave each open question blank"]) assert.equal(changeRequest(t, questions, 42), t);
});
