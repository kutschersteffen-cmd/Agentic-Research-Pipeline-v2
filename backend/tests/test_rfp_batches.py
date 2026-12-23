"""fast-rfp-and-reports slice 2: the model reads the file in batches, an answer is stored as soon as it is ready, and the
part of the file it could not read is named and can be read later."""

from __future__ import annotations

import asyncio
import re
import threading
import time

from arp.platform.llm.base import LLMUsage
from arp.rfp import store
from arp.rfp.detect import DetectedQuestions, ReportedQuestion
from arp.rfp.draft import Cited, DraftOut
from arp.rfp.locations import Layout
from tests import test_rfp_api as api
from tests.test_rfp_api import Standin
from tests.test_rfp_known import add_entry, autofill_again, project, upload, xlsx

env = api.env  # the fixture
PLACEHOLDER = "[Response]"


def lines_to_check(prompt: str) -> dict[str, str]:
    """location -> text of the lines a finding prompt asks the model to check (not its context)."""
    block = prompt.split("Lines to check:\n", 1)[1].split("\n\n", 1)[0]
    return dict(re.match(r"\[([^\]]+)\] (.*)", line).groups() for line in block.splitlines())


class Batched(Standin):
    """Reports the `asks` (question location -> answer location) found in the lines it is asked to check. `fail`: the
    first location of the batches that raise. `hold`: a drafting question -> a flag that must be set before it answers.
    `boom`: drafting questions that raise."""

    def __init__(self, asks=None, fail=(), hold=None, boom=(), eid=None, **kw):
        super().__init__(questions=[], **kw)
        self.asks, self.fail, self.hold, self.boom, self.eid = asks or {}, set(fail), hold or {}, set(boom), eid
        self.checked: list[list[str]] = []  # the lines of every finding call
        self.prompts: list[str] = []  # and its whole prompt

    async def complete_structured(self, *, system, prompt, output_model, **kw):
        if output_model is DetectedQuestions:
            own = lines_to_check(prompt)
            self.checked.append(list(own))
            self.prompts.append(prompt)
            if next(iter(own)) in self.fail:
                raise RuntimeError("the model is down")
            return DetectedQuestions(questions=[ReportedQuestion(location=loc, question=text, answer_location=self.asks[loc])
                                                for loc, text in own.items() if loc in self.asks]), LLMUsage()
        if "RFP question: " in prompt and output_model.__name__ == "DraftOut":
            question = prompt.rsplit("RFP question: ", 1)[1]
            if question in self.boom:
                raise RuntimeError("the model is down")
            if question in self.hold:
                await asyncio.get_running_loop().run_in_executor(None, self.hold[question].wait, 20)
        return await super().complete_structured(system=system, prompt=prompt, output_model=output_model, **kw)


def sheet(lines: int, asks: dict[int, str]) -> bytes:
    """`lines` lines in column A; `asks`: row -> question text, each with a placeholder in column B (a line of its own)."""
    cells = {f"A{r}": f"Note {r}" for r in range(1, lines + 1)}
    for row, text in asks.items():
        cells[f"A{row}"], cells[f"B{row}"] = text, PLACEHOLDER
    return xlsx(cells)


def question(n: int) -> str:
    return f"Question number {n}: how do you handle topic {n}?"


def drafted(eid: int, *questions: str) -> dict:
    return {q: DraftOut(answer="We vote at all meetings.", citations=[Cited(entry_id=eid, quote="vote at all meetings")])
            for q in questions}


def locations(p) -> list[str]:
    return [q["location"] for q in p["questions"]]


def not_checked(p) -> list[tuple[str, str]]:
    return [(r["first"], r["last"]) for r in p["not_checked"]]


# --- batches (AC-42 .. AC-45) ----------------------------------------------------------------------------


def test_a_file_is_read_in_batches(env):  # AC-42
    # 320 cells in A plus 6 placeholders in B: 326 lines, so the question in A150 is line 152, inside the second batch
    rows = {10: 1, 60: 2, 150: 3, 200: 4, 260: 5, 300: 6}
    llm = Batched(asks={f"RFP!A{r}": f"RFP!B{r}" for r in rows})
    body = upload(env, sheet(320, {r: question(n) for r, n in rows.items()}), llm)
    env.run_jobs()
    p = project(env, body["id"])
    assert len(llm.checked) == 3 and p["run_status"] == "done"
    assert sorted(locations(p)) == sorted(f"RFP!A{r}" for r in rows)
    assert len(set(locations(p))) == 6


def test_the_answer_place_may_lie_in_the_next_batch(env):  # AC-42
    # a file of 150 + 1 lines: the question is the last line of the first batch, its placeholder the first of the second
    cells = {f"A{r}": f"Note {r}" for r in range(1, 150)}
    cells["A150"], cells["A151"] = question(1), PLACEHOLDER
    llm = Batched(asks={"RFP!A150": "RFP!A151"})
    body = upload(env, xlsx(cells), llm)
    env.run_jobs()
    (q,) = project(env, body["id"])["questions"]
    assert (q["location"], q["answer_location"]) == ("RFP!A150", "RFP!A151") and len(llm.checked) == 2
    assert "RFP!A151" not in llm.checked[0], "the placeholder is not one of the lines to check in the first batch"
    first = llm.prompts[0]
    assert "[RFP!A151] " + PLACEHOLDER in first.split("Context after", 1)[1], "but the model sees it as context"


def two_batches_fail(env, healthy=True):
    """450 lines in three batches; the first and the third fail twice. Returns (project id, the stand-in, the lines of
    the second batch)."""
    asks = {10: question(1), 100: question(2), 200: question(3), 250: question(4), 350: question(5), 440: question(6)}
    data = sheet(444, asks)
    first = {f"RFP!A{r}": f"RFP!B{r}" for r in asks}
    llm = Batched(asks=first, fail={batch_start(data, 1), batch_start(data, 3)}, eid=add_entry())
    llm.drafts = drafted(llm.eid, question(3))  # of the second batch, question 4 gets no draft
    body = upload(env, data, llm)
    env.run_jobs()
    return body["id"], llm, data


def batch_start(data: bytes, n: int) -> str:
    return Layout(data, ".xlsx").items[150 * (n - 1)][0]


def batch_lines(data: bytes, n: int) -> set[str]:
    return {loc for loc, _ in Layout(data, ".xlsx").items[150 * (n - 1):150 * n]}


def test_batches_that_fail_twice_are_named_and_the_run_is_done(env):  # AC-43
    pid, llm, data = two_batches_fail(env)
    p = project(env, pid)
    assert p["run_status"] == "done"
    assert locations(p) == ["RFP!A200", "RFP!A250"], "only the second batch's questions"
    ranges = not_checked(p)
    assert len(ranges) == 2
    order, second = Layout(data, ".xlsx").order, batch_lines(data, 2)
    for first, last in ranges:
        assert not any(order[first] <= order[loc] <= order[last] for loc in second)
    assert sum(1 for lines in llm.checked if lines[0] == batch_start(data, 1)) == 2, "each batch is tried twice"


def test_auto_fill_again_keeps_the_ranges_while_they_fail(env):  # AC-44
    pid, _, data = two_batches_fail(env)
    before = not_checked(project(env, pid))
    both = Batched(fail={batch_start(data, 1), batch_start(data, 3)})
    p = autofill_again(env, pid, both)
    assert not_checked(p) == before and p["run_status"] == "failed"  # every batch of this run failed
    assert {line for lines in both.checked for line in lines} <= batch_lines(data, 1) | batch_lines(data, 3), \
        "only the lines not read are sent again"
    one = Batched(fail={batch_start(data, 3)})
    p = autofill_again(env, pid, one)
    assert not_checked(p) == before[1:] and p["run_status"] == "done", "a range goes when it was read"


def test_read_the_rest(env):  # AC-45
    pid, _, data = two_batches_fail(env)
    p = project(env, pid)
    kept = {q["location"]: (q["status"], q["answer"]) for q in p["questions"]}
    rest = Batched(asks={f"RFP!A{r}": f"RFP!B{r}" for r in (10, 100, 350, 440)})
    env.llm = rest
    r = env.as_("bob").post(f"/api/rfp/projects/{pid}/autofill", json={"only_not_checked": True})
    assert r.status_code == 200, r.text
    env.run_jobs()
    p = project(env, pid)
    assert {line for lines in rest.checked for line in lines} <= batch_lines(data, 1) | batch_lines(data, 3)
    assert sorted(locations(p)) == sorted(f"RFP!A{r}" for r in (10, 100, 200, 250, 350, 440))
    assert not_checked(p) == [] and p["run_status"] == "done"
    assert {q["location"]: (q["status"], q["answer"]) for q in p["questions"] if q["location"] in kept} == kept
    assert not any(question(4) in prompt for prompt in rest.shown), "a question that was already there is not drafted again"


def test_read_the_rest_without_anything_left_starts_no_run(env):
    pid, _, _ = two_batches_fail(env)
    env.llm = Batched()
    env.as_("bob").post(f"/api/rfp/projects/{pid}/autofill", json={"only_not_checked": True})
    env.run_jobs()
    p = project(env, pid)
    again = env.as_("bob").post(f"/api/rfp/projects/{pid}/autofill", json={"only_not_checked": True})
    assert again.status_code == 200 and again.json()["not_checked"] == p["not_checked"]


# --- answers as they are ready (AC-46, AC-47) ---------------------------------------------------------


def three_unknown(env, **kw):
    eid = add_entry()
    asks = {5: question(1), 6: question(2), 7: question(3)}
    llm = Batched(asks={f"RFP!A{r}": f"RFP!B{r}" for r in asks}, eid=eid, **kw)
    llm.drafts = drafted(eid, question(1), question(2), question(3))
    body = upload(env, sheet(8, asks), llm)
    return body["id"], llm


def test_an_answer_shows_as_soon_as_it_is_ready(env):  # AC-46
    gate = threading.Event()
    eid = add_entry()
    asks = {5: question(1), 6: question(2), 7: question(3)}
    llm = Batched(asks={f"RFP!A{r}": f"RFP!B{r}" for r in asks}, eid=eid, hold={question(2): gate})
    llm.drafts = drafted(eid, question(1), question(2), question(3))
    pid = upload(env, sheet(8, asks), llm)["id"]
    job = threading.Thread(target=env.run_jobs)
    job.start()
    try:
        deadline, p = time.monotonic() + 30, None
        while time.monotonic() < deadline:
            p = project(env, pid)
            if p["answered_count"] == 2:
                break
            time.sleep(0.05)
        assert p["answered_count"] == 2 and p["open_count"] == 1 and p["question_count"] == 3
        by_location = {q["location"]: q["status"] for q in p["questions"]}
        assert by_location == {"RFP!A5": "drafted", "RFP!A6": "no source", "RFP!A7": "drafted"}
    finally:
        gate.set()
        job.join(30)
    p = project(env, pid)
    assert (p["answered_count"], p["open_count"], p["run_status"]) == (3, 0, "done")


def test_a_stored_answer_is_not_counted_as_open(env, monkeypatch):  # AC-46
    """An answer is stored just before its question leaves the run's open ones: a read in between counts it once."""
    pid, _ = three_unknown(env)
    seen, finished = [], store.RunNotes.finished

    def read_then_finish(notes, qid):
        p = project(env, pid)
        seen.append((p["answered_count"], p["open_count"]))
        finished(notes, qid)

    monkeypatch.setattr(store.RunNotes, "finished", read_then_finish)
    env.run_jobs()
    assert len(seen) == 3 and all(answered + still_open == 3 for answered, still_open in seen), seen


def test_an_answer_finished_during_a_read_is_not_lost(env, monkeypatch):  # AC-46
    """The job stores an answer and closes its question between the two reads of one request, whichever read comes first."""
    pid, _ = three_unknown(env)
    seen, finished, reads = [], store.RunNotes.finished, {name: getattr(store, name) for name in ("run_params", "questions_of")}

    def finish_during_a_read(notes, qid):
        def finish_after(name):
            def read(*args):
                out = reads[name](*args)
                finished(notes, qid)
                with store.transaction() as s:
                    s.get(store.m.RfpQuestion, qid).status = store.DRAFTED
                return out
            return read

        with store.transaction() as s:  # not stored yet when the request starts
            s.get(store.m.RfpQuestion, qid).status = store.NO_SOURCE
        with monkeypatch.context() as patch:
            for name in reads:
                patch.setattr(store, name, finish_after(name))
            p = project(env, pid)
        seen.append((p["answered_count"], p["open_count"]))

    monkeypatch.setattr(store.RunNotes, "finished", finish_during_a_read)
    env.run_jobs()
    assert len(seen) == 3 and all(answered + still_open == 3 for answered, still_open in seen), seen


def test_every_draft_failing_ends_the_run_failed(env):  # AC-47
    pid, llm = three_unknown(env, boom={question(1), question(2), question(3)})
    env.run_jobs()
    p = project(env, pid)
    assert p["run_status"] == "failed" and p["answered_count"] == 0 and p["open_count"] == 0
    assert {q["status"] for q in p["questions"]} == {"no source"}


def test_a_failed_draft_leaves_that_question_without_source(env):  # AC-47
    pid, llm = three_unknown(env, boom={question(2)})
    env.run_jobs()
    p = project(env, pid)
    assert {q["location"]: q["status"] for q in p["questions"]} == {"RFP!A5": "drafted", "RFP!A6": "no source", "RFP!A7": "drafted"}
    assert (p["run_status"], p["answered_count"], p["open_count"]) == ("done", 2, 0)
