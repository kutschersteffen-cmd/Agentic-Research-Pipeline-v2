"""Spec rfp-live-figures, slice 3: released case studies as a source of RFP answers (AC-46 to AC-53, AC-47 to AC-49 and AC-52 as unit tests)."""

from __future__ import annotations

from arp.config import get_settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.stewardiq.case_studies.store import NAMESPACE
from arp.rfp import case_studies as cases
from arp.rfp.draft import Cited, DraftOut
from tests.test_engagement_list import ISIN_X
from tests.test_rfp_api import env  # noqa: F401  (a fixture)
from tests.test_rfp_chain import one_question, put_answer
from tests.test_stewardiq_war_room import _company, _engagement, needs_pg

QUESTION = "Give a case study of an engagement."
NAMED = "Alpha Steel AG set a target of 30 % by 2030."
ANON = "A steel company set a target of 30 % by 2030."


def _content(company: str, sentence: str) -> dict:
    return {"header": {"company": company, "sector": "Steel", "theme": "Climate target", "pillars": ["E"], "period": "2025-02-03 to 2026-05-04",
                       "status": "Closed"},
            "reason": "No target.", "goal": "Set a target.", "result": sentence, "next_step": "", "timeline": [], "timeline_more": None, "figure": None}


def _release(pg, issue="iss1", naming="named", slots=("named", "anonymous"), named=NAMED, anon=ANON):
    """An engagement of Alpha Steel and the stored case study of it with these slots released."""
    company = _company(pg, "Alpha Steel AG", isin=ISIN_X)
    _engagement(pg, issue, f"isin_{ISIN_X}", None, theme="climate", status="closed", milestone_stage="contacted")
    released = {"named": {"content": _content("Alpha Steel AG", named), "content_sha256": "sha-named", "record_sha256": "r", "by": "b",
                          "at": "2026-10-01T10:00:00+00:00"} if "named" in slots else None,
                "anonymous": {"content": _content("Steel company", anon), "content_sha256": "sha-anon", "record_sha256": "r", "by": "b",
                              "at": "2026-10-02T10:00:00+00:00"} if "anonymous" in slots else None}
    JsonDocumentRepo(require_dsn(get_settings()), NAMESPACE).update(
        issue, lambda cur: {"version": 1, "texts": {}, "figure": None, "naming": naming, "released": released})
    return company


def _withdraw(slot="named", issue="iss1"):
    def step(cur):
        return {**cur, "released": {**cur["released"], slot: None}}
    JsonDocumentRepo(require_dsn(get_settings()), NAMESPACE).update(issue, step)


def _restore(pg, sha):
    frozen = {"content": _content("Alpha Steel AG", NAMED), "content_sha256": sha, "record_sha256": "r", "by": "b", "at": "2026-10-01T10:00:00+00:00"}
    JsonDocumentRepo(require_dsn(get_settings()), NAMESPACE).update("iss1", lambda cur: {**cur, "released": {**cur["released"], "named": frozen}})


def _cite(quote, issue="iss1"):
    return DraftOut(answer=quote + ".", citations=[Cited(case_study_id=issue, quote=quote)])


def _approve(env, who, q, flags=None):  # noqa: F811
    return env.as_(who).post(f"/api/rfp/projects/{q['project_id']}/questions/{q['id']}/approve", json={"confirmed_flags": flags or []})


@needs_pg
def test_ac_46_a_released_named_case_study_is_a_source(env, pg):  # noqa: F811
    _release(pg)
    q = one_question(env, QUESTION, _cite(NAMED.rstrip(".")))
    assert q["status"] == "drafted"
    [src] = q["sources"]
    assert (src["kind"], src["slot"], src["issue_id"], src["released_at"]) == ("case_study", "named", "iss1", "2026-10-01")
    assert src["title"].startswith("Alpha Steel AG") and src["quote"] == NAMED.rstrip(".")


@needs_pg
def test_ac_47_an_anonymous_case_study_never_shows_the_name(env, pg):  # noqa: F811
    _release(pg, naming="anonymous")
    q = one_question(env, QUESTION, _cite(ANON.rstrip(".")))
    assert "Alpha Steel" not in env.llm.shown[0]
    [src] = q["sources"]
    assert (src["slot"], src["title"]) == ("anonymous", "Anonymous, Climate target")


@needs_pg
def test_ac_48_naming_named_with_only_the_anonymous_version_released(env, pg):  # noqa: F811
    _release(pg, slots=("anonymous",))
    q = one_question(env, QUESTION, _cite(ANON.rstrip(".")))
    assert q["sources"][0]["slot"] == "anonymous" and "Alpha Steel" not in env.llm.shown[0]


@needs_pg
def test_ac_49_a_draft_case_study_is_never_shown(env, pg):  # noqa: F811
    _release(pg, slots=())
    q = one_question(env, QUESTION, _cite(NAMED.rstrip(".")))
    assert "Alpha Steel" not in env.llm.shown[0] and q["status"] == "no source"


@needs_pg
def test_ac_52_the_quote_is_from_the_released_text_not_the_record(env, pg):  # noqa: F811
    _release(pg)
    JsonDocumentRepo(require_dsn(get_settings()), NAMESPACE).update("iss1", lambda cur: {**cur, "texts": {"result": {"value": "Changed after.", "authors": ["x"]}}})
    q = one_question(env, QUESTION, _cite(NAMED.rstrip(".")))
    assert q["sources"][0]["quote"] == NAMED.rstrip(".") and "Changed after" not in env.llm.shown[0]


@needs_pg
def test_the_mark_copied_with_the_id_still_cites_the_case_study(env, pg):  # noqa: F811
    _release(pg)
    for copied in ("Ciss1", "[Ciss1]", " iss1 "):
        q = one_question(env, QUESTION, _cite(NAMED.rstrip("."), copied))
        assert q["status"] == "drafted" and q["sources"][0]["issue_id"] == "iss1", copied


@needs_pg
def test_a_quote_that_is_not_in_the_released_text_fails_the_step(env, pg):  # noqa: F811
    _release(pg)
    q = one_question(env, QUESTION, _cite("Alpha Steel AG closed its last plant"))
    assert q["status"] == "no source"


@needs_pg
def test_a_citation_with_two_kinds_of_source_fails_the_step(env, pg):  # noqa: F811
    _release(pg)
    q = one_question(env, QUESTION, DraftOut(answer=NAMED, citations=[Cited(case_study_id="iss1", entry_id=1, quote=NAMED.rstrip("."))]))
    assert q["status"] == "no source"


@needs_pg
def test_a_question_without_the_words_is_offered_no_case_study(env, pg):  # noqa: F811
    _release(pg)
    one_question(env, "Please describe your firm.", DraftOut())
    assert not any("Alpha Steel" in prompt for prompt in env.llm.shown)


@needs_pg
def test_ac_50_51_approving_after_a_withdrawal_is_refused_and_a_case_study_answer_is_no_library_entry(env, pg):  # noqa: F811
    _release(pg)
    q = one_question(env, QUESTION, _cite(NAMED.rstrip(".")))
    library = len(env.as_("bob").get("/api/rfp/library").json())
    _withdraw()
    r = _approve(env, "bob", q, ["check figure"])
    assert (r.status_code, r.json()["detail"]) == (409, cases.GONE)
    assert next(x for x in env.as_("bob").get(f"/api/rfp/projects/{q['project_id']}").json()["questions"])["status"] == "drafted"
    _restore(pg, "sha-other")  # released again as another version: still gone
    assert _approve(env, "bob", q, ["check figure"]).status_code == 409
    _restore(pg, "sha-named")  # the version the answer cites is released again
    r = _approve(env, "bob", q, ["check figure"])
    assert r.status_code == 200, r.text
    assert len(env.as_("bob").get("/api/rfp/library").json()) == library


@needs_pg
def test_ac_53_an_edit_marks_the_gone_version_and_the_answer_can_be_approved(env, pg):  # noqa: F811
    _release(pg)
    q = one_question(env, QUESTION, _cite(NAMED.rstrip(".")))
    _withdraw()
    library = len(env.as_("bob").get("/api/rfp/library").json())
    edited = put_answer(env, q, "Alpha Steel AG set a target of 30 % by 2030, we checked.")
    assert edited["flags"] == ["check figure", "withdrawn case study"] and edited["sources"][0]["withdrawn"] is True
    assert _approve(env, "carol", q, edited["flags"]).status_code == 200
    assert len(env.as_("bob").get("/api/rfp/library").json()) == library


# --- slice 4: Use in RFP Q&A ---------------------------------------------------------------------------------------------

ANSWER = ("Alpha Steel AG, Climate target, 2025-02-03 to 2026-05-04\n\nReason: No target.\n\nGoal: Set a target.\n\n"
          f"Result: {NAMED}")


def _insert(env, who, q, **body):  # noqa: F811
    body = {"issue_id": "iss1", "content_sha256": "sha-named", "seen_answer": q["answer"], **body}
    return env.as_(who).post(f"/api/rfp/projects/{q['project_id']}/questions/{q['id']}/case-study", json=body)


def _blank(env):  # noqa: F811
    return one_question(env, "Please describe your firm.", None)


@needs_pg
def test_ac_54_an_inserted_case_study_is_an_edited_answer_with_one_source(env, pg):  # noqa: F811
    _release(pg)
    q = _blank(env)
    r = _insert(env, "alice", q)
    assert r.status_code == 200, r.text
    got = next(x for x in r.json()["questions"] if x["id"] == q["id"])
    assert (got["answer"], got["status"], got["last_editor"]) == (ANSWER, "edited", "alice")
    [src] = got["sources"]
    assert (src["kind"], src["quote"]) == ("case_study", ANSWER.partition("\n")[2].strip())
    assert got["flags"] == ["check figure"]  # the figures of the text, as for any answer


@needs_pg
def test_ac_55_56_57_the_refusals(env, pg):  # noqa: F811
    _release(pg)
    q = _blank(env)
    r = _insert(env, "alice", q, seen_answer="x")
    assert (r.status_code, r.json()["detail"]) == (409, "The answer has changed. Load the RFP again.")
    assert _insert(env, "alice", q, content_sha256="sha-other").json()["detail"] == "The case study is no longer released."
    assert _insert(env, "alice", q, issue_id="nope").status_code == 404
    assert env.as_("alice").post("/api/rfp/projects/999/questions/1/case-study", json={"issue_id": "iss1", "content_sha256": "x", "seen_answer": ""}).status_code == 404
    _withdraw()
    assert _insert(env, "alice", q).json()["detail"] == "The case study is no longer released."
    now = next(x for x in env.as_("bob").get(f"/api/rfp/projects/{q['project_id']}").json()["questions"] if x["id"] == q["id"])
    assert (now["answer"], now["status"]) == ("", "no source")


@needs_pg
def test_ac_56_a_settled_question_is_refused(env, pg):  # noqa: F811
    _release(pg)
    blank = _blank(env)
    q = put_answer(env, blank, "Our own words.") | {"project_id": blank["project_id"]}
    assert _approve(env, "carol", q, []).status_code == 200
    assert _insert(env, "alice", q).json()["detail"] == "This question is already settled."


@needs_pg
def test_ac_58_a_viewer_may_neither_insert_nor_list(env, pg):  # noqa: F811
    company = _release(pg)
    q = _blank(env)
    assert _insert(env, "vic", q).status_code == 403
    assert env.as_("vic").get(f"/api/rfp/case-studies?company_uuid={company}").status_code == 403


@needs_pg
def test_the_list_of_a_company_holds_the_version_the_rule_picks_and_every_engagement(env, pg):  # noqa: F811
    company = _release(pg, slots=("anonymous",))
    _engagement(pg, "iss2", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="contacted")
    got = env.as_("alice").get(f"/api/rfp/case-studies?company_uuid={company}").json()
    [one] = got["released"]
    assert (one["issue_id"], one["slot"], one["title"], one["content_sha256"]) == ("iss1", "anonymous", "Anonymous, Climate target", "sha-anon")
    assert one["text"].startswith("Anonymous, Climate target, 2025-02-03 to 2026-05-04\n\nReason:") and "Alpha Steel" not in one["text"]
    assert sorted(e["issue_id"] for e in got["engagements"]) == ["iss1", "iss2"] and got["engagements"][0]["company_id"] == f"isin_{ISIN_X}"
    _engagement(pg, "iss3", f"isin_{ISIN_X}", None, theme="Scope 3 reduction in the chemicals value chain", status="open", milestone_stage="contacted")
    themes = {e["issue_id"]: e["theme"] for e in env.as_("alice").get(f"/api/rfp/case-studies?company_uuid={company}").json()["engagements"]}
    assert themes["iss3"] == "Scope 3 reduction in the chemicals value chain"  # outside the catalogue: the stored text, not `Individual`
    assert env.as_("alice").get("/api/rfp/case-studies?company_uuid=00000000-0000-0000-0000-000000000000").status_code == 404
    assert env.as_("alice").get("/api/rfp/case-studies?company_uuid=nope").status_code == 404


@needs_pg
def test_ac_59_a_company_without_a_released_case_study_lists_its_engagements_only(env, pg):  # noqa: F811
    company = _release(pg, slots=())
    got = env.as_("alice").get(f"/api/rfp/case-studies?company_uuid={company}").json()
    assert got["released"] == [] and [e["issue_id"] for e in got["engagements"]] == ["iss1"]
