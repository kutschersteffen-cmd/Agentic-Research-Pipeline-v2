"""fast-rfp-and-reports slice 1: questions the library already answers are filled in at upload, without a model."""

from __future__ import annotations

import asyncio
import io
import threading
import time
from collections import Counter
from datetime import date

import pytest
from docx import Document
from openpyxl import Workbook
from sqlalchemy import select

from arp.api.deps import get_run_store
from arp.api.routers import rfp
from arp.db import models as m
from arp.db.session import transaction
from arp.job_runtime.job_manager import JobManager
from arp.rfp import store
from arp.rfp.detect import DetectedQuestions
from arp.rfp.draft import Cited, DraftOut, Entry, FactCheck
from arp.rfp.match import SAME, SIMILAR, Matcher
from arp.rfp.stewardship_bridge import LIVE_STEWARDSHIP_DOC_ID, LIVE_STEWARDSHIP_TITLE
from tests import test_rfp_api as api
from tests.test_rfp_api import Standin

env = api.env  # the fixture

E_Q, E_A = "Do you vote at all meetings?", "Yes, we vote at all meetings of our funds."
SIM_Q = "Do you publish a stewardship report every year for clients?"
SIM_ASKED = "Do you publish a stewardship report every year for all clients?"
SIM_A = "Yes, we publish a stewardship report every year."
FUTURE, PAST = date(2027, 6, 30), date(2026, 1, 1)
FOUND = FactCheck(unanswered=["the part about all clients"])


class Scripted(Standin):
    """The stand-in with a call counter, a queue of answers for the second model, and a hook run at each check."""

    def __init__(self, *, checks=(), on_check=None, fail_detect=False, **kw):
        super().__init__(questions=kw.pop("questions", []), **kw)
        self.calls, self.checks, self.on_check, self.fail_detect = Counter(), list(checks), on_check, fail_detect

    async def complete_structured(self, *, system, prompt, output_model, **kw):
        self.calls[output_model.__name__] += 1
        if output_model is DetectedQuestions and self.fail_detect:
            raise RuntimeError("the model is down")
        if output_model is FactCheck:
            if self.on_check:
                self.on_check()
            if self.checks:
                item = self.checks.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item, api.LLMUsage()
        return await super().complete_structured(system=system, prompt=prompt, output_model=output_model, **kw)


def add_entry(question=E_Q, answer=E_A, *, approved_on=date(2026, 6, 10), review_by=FUTURE, status="active", **kw) -> int:
    with transaction() as s:
        e = m.RfpLibraryEntry(question=question, answer=answer, tags=[], approved_on=approved_on, review_by=review_by,
                              has_figures=any(c.isdigit() for c in answer), status=status, **{"written_by": "seed", **kw})
        s.add(e)
        s.flush()
        return e.id


def entries() -> list[m.RfpLibraryEntry]:
    with transaction() as s:
        rows = list(s.scalars(select(m.RfpLibraryEntry).order_by(m.RfpLibraryEntry.id)))
        s.expunge_all()
        return rows


def xlsx(cells: dict[str, str], merges=()) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "RFP"
    for ref, value in cells.items():
        ws[ref] = value
    for rng in merges:
        ws.merge_cells(rng)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def upload(env, data, llm, name="rfp.xlsx"):
    env.llm = llm
    r = env.as_("alice").post("/api/rfp/projects", data={"investor": "Pension Fund"}, files={"file": (name, data)})
    assert r.status_code == 200, r.text
    return r.json()


def project(env, pid):
    return env.as_("bob").get(f"/api/rfp/projects/{pid}").json()


def run(env, data, llm, name="rfp.xlsx"):
    """Uploads, runs the job, returns the project."""
    body = upload(env, data, llm, name)
    env.run_jobs()
    return project(env, body["id"])


def autofill_again(env, pid, llm):
    env.llm = llm
    r = env.as_("bob").post(f"/api/rfp/projects/{pid}/autofill", json={})
    assert r.status_code == 200, r.text
    env.run_jobs()
    return project(env, pid)


def seed_project(questions: list[dict]) -> int:
    """A finished project with the given question rows (fields of RfpQuestion)."""
    with transaction() as s:
        p = m.RfpProject(investor="X", filename="x.xlsx", content_key="k", run_status="done", created_by="alice")
        s.add(p)
        s.flush()
        s.add_all(m.RfpQuestion(project_id=p.id, position=i, location=f"RFP!A{i + 2}", answer_location=f"RFP!B{i + 2}",
                                **{"answer": "", "flags": [], "sources": [], **q}) for i, q in enumerate(questions))
        return p.id


def copy_row(eid, match=SAME, answer=E_A, question=E_Q, flags=(), checked=None):
    src = {"entry_id": eid, "quote": answer, "match": match} | ({} if checked is None else {"checked": checked})
    return dict(question=question, answer=answer, status="drafted", flags=list(flags), sources=[src], base_entry_id=eid)


# --- finding and filling at upload ------------------------------------------------------------------


def test_same_question_is_in_the_upload_response_without_a_model(env):  # AC-1, AC-2
    eid = add_entry()
    llm = Scripted()
    body = upload(env, xlsx({"A2": "do you vote at all  meetings", "B2": None}), llm)
    (q,) = body["questions"]
    assert (q["location"], q["answer_location"], q["status"], q["answer"], q["flags"]) == ("RFP!A2", "RFP!B2", "drafted", E_A, [])
    assert q["base_entry_id"] == eid and body["run_status"] == "detecting"
    env.run_jobs()
    assert not (llm.calls.keys() - {"DetectedQuestions"})  # no drafting and no checking call


def _places(env, cells, merges=(), **kw):
    add_entry()
    return [(q["location"], q["answer_location"]) for q in upload(env, xlsx(cells, merges), Scripted(**kw))["questions"]]


def test_where_the_answer_goes(env):  # AC-3, AC-4, AC-5, AC-6, AC-7
    assert _places(env, {"A2": E_Q, "B2": "[Response]"}) == [("RFP!A2", "RFP!B2")]
    assert _places(env, {"A2": E_Q, "B2": "Answer text", "A3": "[Response]"}) == [("RFP!A2", "RFP!A3")]
    header = {"A1": "Question", "B1": "Weight", "C1": "Answer", "A2": E_Q}
    assert _places(env, header) == []  # two empty cells in the row
    assert _places(env, header | {"C2": "x"}) == [("RFP!A2", "RFP!B2")]  # one empty cell left, to the right
    assert _places(env, {"A2": E_Q}, merges=["A2:C2"]) == []
    assert _places(env, {"A2": E_Q, "B2": "text", "A3": "text"}) == []
    assert _places(env, {"A2": E_Q}) == [("RFP!A2", "RFP!B2")]  # a sheet with one used column: the next column


def test_merged_question_is_left_to_the_model_and_exports(env):  # AC-6
    add_entry()
    p = run(env, xlsx({"A2": E_Q}, merges=["A2:C2"]), Scripted())
    assert p["questions"] == []
    assert env.as_("bob").get(f"/api/rfp/projects/{p['id']}/export").status_code == 200


def test_word_paragraph_and_table_cell(env):  # AC-8
    add_entry()
    doc = Document()
    doc.add_paragraph(E_Q)
    doc.add_table(rows=1, cols=2).rows[0].cells[0].text = E_Q
    out = io.BytesIO()
    doc.save(out)
    body = upload(env, out.getvalue(), Scripted(), "rfp.docx")
    assert [(q["location"], q["answer_location"]) for q in body["questions"]] == [("P0", "P0"), ("T0R0C0", "T0R0C1")]


def docx_bytes(build) -> bytes:
    doc = Document()
    build(doc)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_word_table_with_several_rows(env):  # AC-8
    add_entry()

    def build(doc):
        table = doc.add_table(rows=5, cols=2)
        for row in table.rows:
            row.cells[0].text = E_Q

    body = upload(env, docx_bytes(build), Scripted(), "rfp.docx")
    assert [(q["location"], q["answer_location"]) for q in body["questions"]] == [(f"T0R{r}C0", f"T0R{r}C1") for r in range(5)]


def test_word_merged_cells_are_left_to_the_model(env):  # AC-6
    add_entry()

    def build(doc):
        table = doc.add_table(rows=4, cols=2)
        for row in table.rows:
            row.cells[0].text = E_Q
        table.cell(3, 0).merge(table.cell(3, 1))

    body = upload(env, docx_bytes(build), Scripted(), "rfp.docx")
    # the merged row, and the row above it (its neighbour below is merged), are left to the model
    assert [q["location"] for q in body["questions"]] == ["T0R0C0", "T0R1C0"]


def test_word_cell_with_blank_paragraphs_is_not_a_placeholder(env):  # AC-5
    add_entry()

    def build(doc):
        table = doc.add_table(rows=1, cols=3)
        table.rows[0].cells[0].text = E_Q
        table.rows[0].cells[1].add_paragraph("")  # two blank paragraphs: the cell reads "\n"

    assert upload(env, docx_bytes(build), Scripted(), "rfp.docx")["questions"] == []  # two empty cells in the row


def test_a_huge_merged_range_is_read_without_loading_its_cells():  # AC-6
    from zipfile import ZIP_DEFLATED, ZipFile

    from arp.rfp.locations import Layout

    src = ZipFile(io.BytesIO(xlsx({"A2": E_Q})))
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"</sheetData>", b'</sheetData><mergeCells count="1"><mergeCell ref="D1:M1048576"/></mergeCells>')
            dst.writestr(info, data)
    layout = Layout(out.getvalue(), ".xlsx")
    start = time.perf_counter()
    assert layout._is_merged("RFP!D1") and layout._is_merged("RFP!M1048576") and layout._is_merged("RFP!E500")
    assert not layout._is_merged("RFP!C5") and not layout._is_merged("RFP!N5") and not layout._is_merged("Other!E5")
    assert time.perf_counter() - start < 1


def test_stale_and_several_answers(env):  # AC-9, AC-10, AC-11
    eid = add_entry(review_by=PAST)
    (q,) = upload(env, xlsx({"A2": E_Q, "B2": None}), Scripted())["questions"]
    assert q["flags"] == ["stale source"] and q["base_entry_id"] == eid
    with transaction() as s:
        s.get(m.RfpLibraryEntry, eid).status = "retired"
    assert upload(env, xlsx({"A2": E_Q}), Scripted())["questions"] == []
    add_entry(answer="Old.", approved_on=date(2026, 1, 10))
    newest = add_entry(answer="New.", approved_on=date(2026, 6, 10))
    (q,) = upload(env, xlsx({"A2": E_Q}), Scripted())["questions"]
    assert (q["answer"], q["base_entry_id"]) == ("New.", newest) and "several answers" in q["flags"]


def test_slow_step_is_ignored(env, monkeypatch):  # AC-20
    add_entry()
    monkeypatch.setattr(store, "KNOWN_STEP_SECONDS", 0.05)
    monkeypatch.setattr(store, "known_questions", lambda *a: time.sleep(0.5))
    llm = Scripted(questions=[("RFP!A2", E_Q, "RFP!B2")])
    body = upload(env, xlsx({"A2": E_Q}), llm)
    assert body["questions"] == [] and body["run_status"] == "detecting"
    env.run_jobs()
    (q,) = project(env, body["id"])["questions"]
    assert (q["status"], q["answer"]) == ("drafted", E_A)


def test_job_does_not_send_known_locations(env):  # AC-21
    add_entry()
    data = xlsx({"A2": E_Q, "A3": "Do you use derivatives for leverage?"})
    llm = Scripted(fail_detect=True)
    body = upload(env, data, llm)
    env.run_jobs()
    p = project(env, body["id"])
    assert p["run_status"] == "failed" and [q["location"] for q in p["questions"]] == ["RFP!A2"]
    first = p["questions"][0]
    again = Scripted(questions=[("RFP!A2", E_Q, "RFP!B2"), ("RFP!A3", "Do you use derivatives for leverage?", "RFP!B3")])
    p = autofill_again(env, body["id"], again)
    assert [q["location"] for q in p["questions"]] == ["RFP!A2", "RFP!A3"] and p["questions"][0] == first
    assert p["run_status"] == "done"


def test_finding_is_not_repeated_when_done(env):  # AC-22, AC-23
    add_entry()
    p = run(env, xlsx({"A2": E_Q}), Scripted())
    again = Scripted()
    autofill_again(env, p["id"], again)
    autofill_again(env, p["id"], again)
    assert again.calls["DetectedQuestions"] == 0
    run_id = project_run_id(p["id"])
    JobManager(get_run_store())._update(run_id, lambda man: man.params.pop("finding_done"))  # a project from before slice 1
    autofill_again(env, p["id"], again)
    assert again.calls["DetectedQuestions"] == 0


def project_run_id(pid):
    with transaction() as s:
        return s.get(m.RfpProject, pid).run_id


def test_a_person_editing_while_same_questions_are_filled_wins(env):  # AC-39
    add_entry()
    pid = seed_project([dict(question=E_Q, status="no source")])
    qid = next(q["id"] for q in project(env, pid)["questions"])
    started, put = threading.Event(), []

    def edit():
        started.set()
        put.append(env.as_("alice").put(f"/api/rfp/projects/{pid}/questions/{qid}", json={"answer": "Mine."}).status_code)

    real, thread = store.drafted_from, threading.Thread(target=edit)

    def slow(*a, **kw):  # the edit starts while the job holds the question
        if not thread.is_alive() and not put:
            thread.start()
            started.wait(5)
            time.sleep(0.5)
        return real(*a, **kw)

    store.drafted_from = slow
    try:
        asyncio.run(store.autofill(pid, Scripted(), Scripted()))
    finally:
        store.drafted_from = real
    thread.join(10)
    (q,) = project(env, pid)["questions"]
    assert put == [200] and (q["status"], q["answer"]) == ("edited", "Mine.")


# --- similar questions -------------------------------------------------------------------------------


def similar_upload(env, drafts=None, **kw):
    """The library has SIM_Q; the file asks SIM_ASKED. `drafts(entry_id)`: the stand-in's drafts."""
    eid = add_entry(SIM_Q, SIM_A)
    llm = Scripted(drafts=drafts(eid) if drafts else None, **kw)
    return llm, upload(env, xlsx({"A2": SIM_ASKED}), llm)


def test_similar_question_is_flagged(env):  # AC-12
    _, body = similar_upload(env)
    (q,) = body["questions"]
    assert (q["status"], q["answer"], q["flags"]) == ("drafted", SIM_A, ["similar question"])


def test_similar_check_passes_the_flag_goes(env):  # AC-13
    llm, body = similar_upload(env)
    env.run_jobs()
    (q,) = project(env, body["id"])["questions"]
    assert q["flags"] == [] and q["answer"] == SIM_A and llm.calls["FactCheck"] == 1 and q["unchanged"]


def test_similar_check_finds_something_new_draft(env):  # AC-14
    new = "We publish a report every year."
    llm, body = similar_upload(env, checks=[FOUND, FactCheck()], drafts=lambda eid: {
        SIM_ASKED: DraftOut(answer=new, citations=[Cited(entry_id=eid, quote="publish a stewardship report")])})
    env.run_jobs()
    (q,) = project(env, body["id"])["questions"]
    assert (q["answer"], q["flags"], q["status"]) == (new, [], "drafted")


def test_similar_check_finds_something_no_draft(env):  # AC-15
    llm, body = similar_upload(env, checks=[FOUND])
    env.run_jobs()
    p = autofill_again(env, body["id"], Scripted())
    assert [(q["status"], q["answer"], q["flags"]) for q in p["questions"]] == [("no source", "", [])]


def test_similar_check_error_keeps_answer_until_next_run(env):  # AC-16
    llm, body = similar_upload(env, checks=[RuntimeError("down")])
    env.run_jobs()
    (q,) = project(env, body["id"])["questions"]
    assert (q["answer"], q["flags"]) == (SIM_A, ["similar question"])
    (q,) = autofill_again(env, body["id"], Scripted())["questions"]
    assert q["flags"] == [] and q["answer"] == SIM_A


def test_similar_check_never_overwrites_a_persons_edit(env):  # AC-17
    add_entry(SIM_Q, SIM_A)
    def edit():  # a person rewrites the answer while the second model checks it
        with transaction() as s:
            q = s.scalars(select(m.RfpQuestion)).one()
            q.answer, q.status = "Mine.", "edited"

    body = upload(env, xlsx({"A2": SIM_ASKED}), Scripted(checks=[FOUND], on_check=edit))
    env.run_jobs()
    (q,) = project(env, body["id"])["questions"]
    assert (q["answer"], q["status"]) == ("Mine.", "edited")


def test_approved_similar_answer_is_not_checked_again(env):  # AC-18
    llm, body = similar_upload(env, checks=[RuntimeError("down")])
    env.run_jobs()
    q = body["questions"][0]
    r = env.as_("bob").post(f"/api/rfp/projects/{body['id']}/questions/{q['id']}/approve", json={"confirmed_flags": ["similar question"]})
    assert r.status_code == 200, r.text
    (q,) = autofill_again(env, body["id"], Scripted(checks=[FOUND]))["questions"]
    assert (q["status"], q["answer"]) == ("approved", SIM_A)


LONG = "Do you publish a stewardship report every year for all of your institutional clients and describe how you review it"


@pytest.mark.parametrize(("base", "asked"), [
    (f"{LONG} in 2024?", f"{LONG} in 2025?"),  # 21 of 23 words alike, but the number differs
    (f"{LONG}?", f"{LONG} in 2025?"),  # a number only on one side
    (f"{LONG}?", LONG.replace("Do you publish", "Do you not publish") + "?"),  # a negation only on one side
    ("Do you vote yearly?", "Yearly: do you vote?"),  # the same four words, in another order: fewer than 5 words
])
def test_pairs_that_are_not_similar(base, asked):  # AC-19
    assert Matcher([Entry(1, base, "A", FUTURE)]).match(asked) is None


def test_pairs_that_are_similar():  # AC-19: the controls of the pairs above
    assert Matcher([Entry(1, f"{LONG} in 2024?", "A", FUTURE)]).match(f"{LONG} in 2024 again?").kind == SIMILAR
    assert Matcher([Entry(1, f"{LONG}?", "A", FUTURE)]).match(f"{LONG} please?").kind == SIMILAR


def test_match_kinds():
    entry = Entry(1, SIM_Q, "A", FUTURE)
    assert Matcher([entry]).match("do you  publish a stewardship report every year for clients").kind == SAME
    assert Matcher([entry]).match(SIM_ASKED).kind == SIMILAR
    assert Matcher([entry]).match(SIM_ASKED, similar=False) is None
    assert Matcher([Entry(1, "Do you vote?", "A", FUTURE)]).match("Do you vote at all?") is None  # fewer than 5 words


# --- approve all unchanged ---------------------------------------------------------------------------


def seed_six():
    """3 copies without flags, 2 with `check figure`, 1 draft the model worded."""
    eid, figure = add_entry(), add_entry("What is your AUM?", "EUR 12bn.")
    rows = [copy_row(eid, question=f"Q{i}") for i in range(3)]
    rows += [copy_row(figure, answer="EUR 12bn.", question=f"F{i}", flags=["check figure"]) for i in range(2)]
    rows.append(dict(question="Model", answer="Mine.", status="drafted", sources=[{"entry_id": eid, "quote": E_A}], base_entry_id=eid))
    pid = seed_project(rows)
    with transaction() as s:
        return pid, [q.id for q in store.questions_of(s, pid)]


def approve_all(env, who, pid, ids, confirm):
    return env.as_(who).post(f"/api/rfp/projects/{pid}/approve-unchanged", json={"question_ids": ids, "confirm_figures": confirm})


def test_approve_unchanged_without_and_with_figures(env):  # AC-24, AC-25, AC-26
    pid, ids = seed_six()
    assert approve_all(env, "alice", pid, ids, True).status_code == 403
    assert project(env, pid)["questions"][0]["status"] == "drafted"
    r = approve_all(env, "bob", pid, ids, False).json()
    assert (r["approved"], r["skipped"]) == (3, 3)
    r = approve_all(env, "carol", pid, ids, True).json()
    assert (r["approved"], r["skipped"]) == (2, 4)
    assert [q["status"] for q in r["project"]["questions"]] == ["approved"] * 5 + ["drafted"]


def test_approve_unchanged_only_the_shown_ids(env):  # AC-27
    eid = add_entry()
    pid = seed_project([copy_row(eid, question=E_Q + str(i)) for i in range(2)])
    with transaction() as s:
        first = store.questions_of(s, pid)[0].id
    r = approve_all(env, "bob", pid, [first], False).json()
    assert r["approved"] == 1 and [q["status"] for q in r["project"]["questions"]] == ["approved", "drafted"]


def test_approve_unchanged_own_answers_only_for_the_dev_sign_in(env):
    eid = add_entry()
    pid = seed_project([copy_row(eid, question=f"Q {who}") | {"last_editor": who} for who in ("bob", "dev")])
    with transaction() as s:
        ids = [q.id for q in store.questions_of(s, pid)]
    r = approve_all(env, "bob", pid, ids[:1], False).json()
    assert (r["approved"], r["skipped"]) == (0, 1)
    r = approve_all(env, "dev", pid, ids, False).json()
    assert (r["approved"], r["skipped"]) == (2, 0)


def test_approve_unchanged_skips_a_model_copy_and_a_retired_base(env):  # AC-28, AC-29
    eid, other = add_entry(), add_entry("Other?", "Other.")
    model = copy_row(eid, question="Different?") | {"sources": [{"entry_id": eid, "quote": E_A}]}
    pid = seed_project([model, copy_row(other, answer="Other.", question="Other?")])
    with transaction() as s:
        ids = [q.id for q in store.questions_of(s, pid)]
        s.get(m.RfpLibraryEntry, other).status = "retired"
    r = approve_all(env, "bob", pid, ids, True).json()
    assert (r["approved"], r["skipped"]) == (0, 2)


def test_similar_copy_needs_its_check(env):
    eid = add_entry(SIM_Q, SIM_A)
    pid = seed_project([copy_row(eid, SIMILAR, SIM_A, SIM_ASKED, ["similar question"], checked=False),
                        copy_row(eid, SIMILAR, SIM_A, SIM_ASKED + " Really?", checked=True)])
    with transaction() as s:
        ids = [q.id for q in store.questions_of(s, pid)]
    assert approve_all(env, "bob", pid, ids, True).json()["approved"] == 1


# --- the library does not fill with copies -----------------------------------------------------------


def approve(env, who, pid, qid, flags=()):
    return env.as_(who).post(f"/api/rfp/projects/{pid}/questions/{qid}/approve", json={"confirmed_flags": list(flags)})


def test_approving_a_copy_adds_no_entry(env):  # AC-30
    add_entry()
    body = upload(env, xlsx({"A2": E_Q}), Scripted())
    assert approve(env, "bob", body["id"], body["questions"][0]["id"]).status_code == 200
    assert len(entries()) == 1


def test_approving_renews_a_stale_entry(env):  # AC-31
    eid = add_entry(review_by=PAST)
    body = upload(env, xlsx({"A2": E_Q}), Scripted())
    approve(env, "bob", body["id"], body["questions"][0]["id"], ["stale source"])
    (e,) = entries()
    assert (e.id, e.review_by, e.approved_on, e.owner) == (eid, date(2027, 10, 21), date(2026, 10, 21), "bob")


def test_edit_keeps_an_entry_that_was_renewed_or_is_used_elsewhere(env):  # AC-32, AC-33
    eid = add_entry(source_file="lib.xlsx", source_location="A1", written_by=None)
    first, second = (upload(env, xlsx({"A2": E_Q}), Scripted()) for _ in range(2))
    approve(env, "bob", first["id"], first["questions"][0]["id"])
    approve(env, "carol", second["id"], second["questions"][0]["id"])
    r = env.as_("alice").put(f"/api/rfp/projects/{first['id']}/questions/{first['questions'][0]['id']}", json={"answer": "Changed."})
    assert r.status_code == 200 and [e.status for e in entries()] == ["active"] and entries()[0].id == eid


def test_edit_retires_the_entry_the_project_made(env):  # AC-34
    add_entry("Describe your firm.", "We are a firm.")
    body = upload(env, xlsx({"A2": "Please describe your firm."}), Scripted(questions=[("RFP!A2", "Please describe your firm.", "RFP!B2")]))
    env.run_jobs()
    qid = project(env, body["id"])["questions"][0]["id"]
    q = env.as_("alice").put(f"/api/rfp/projects/{body['id']}/questions/{qid}", json={"answer": "Our own words."}).json()["questions"][0]
    assert approve(env, "bob", body["id"], q["id"], q["flags"]).status_code == 200
    assert [e.status for e in entries()] == ["active", "active"]
    env.as_("alice").put(f"/api/rfp/projects/{body['id']}/questions/{q['id']}", json={"answer": "Edited again."})
    assert [e.status for e in entries()] == ["active", "retired"]


def test_a_learned_wording_is_the_same_question_next_time(env):  # AC-35
    llm, body = similar_upload(env)
    env.run_jobs()
    assert approve(env, "bob", body["id"], body["questions"][0]["id"]).status_code == 200
    assert len(entries()) == 2
    (q,) = upload(env, xlsx({"A2": SIM_ASKED}), Scripted())["questions"]
    assert (q["status"], q["flags"]) == ("drafted", [])


def test_the_editor_cannot_approve_their_own_edit(env):  # AC-37
    add_entry()
    body = upload(env, xlsx({"A2": E_Q}), Scripted())
    q = body["questions"][0]
    env.as_("bob").put(f"/api/rfp/projects/{body['id']}/questions/{q['id']}", json={"answer": "Edited."})
    assert approve(env, "bob", body["id"], q["id"]).status_code == 403


def test_an_answer_with_live_figures_opens_and_is_no_library_entry(env):
    pid = seed_project([{"question": "How did you vote?", "answer": "We voted on 42 items.", "status": "drafted",
                         "flags": ["check figure"], "sources": [{"document_id": LIVE_STEWARDSHIP_DOC_ID, "quote": "42 ballot items", "page": None}]}])
    (q,) = project(env, pid)["questions"]
    assert [(s["kind"], s["document_id"], s["title"], s["quote"]) for s in q["sources"]] == [("document", None, LIVE_STEWARDSHIP_TITLE, "42 ballot items")]
    before = rfp.before_approval(pid, q["id"])
    assert approve(env, "bob", pid, q["id"], ["check figure"]).json()["questions"][0]["status"] == "approved"
    assert entries() == []
    assert rfp.take_back_approval(pid, q["id"], before, "bob") is True
    assert project(env, pid)["questions"][0]["status"] == "drafted"
    assert rfp.take_back_approval(pid, q["id"], before, "bob") is False
