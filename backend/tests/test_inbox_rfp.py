"""Drafted RFP answers in the Inbox (spec home-inbox-tasks)."""

from __future__ import annotations

from arp.api.inbox import rfp_answers
from arp.schemas.rfp import RfpSourceOut
from tests.test_rfp_api import NO_DERIVATIVES, _a4_written_by, _entries, _q, _url, env  # noqa: F401  (env is a fixture)

STALE = "This changed in the meantime. Check it again."


def _part(env, who, task, key):  # noqa: F811
    r = env.as_(who).get("/api/inbox/part", params={"task": task, "key": key})
    assert r.status_code == 200, r.text
    return r.json()


def _decide(env, who, verb, ref, **body):  # noqa: F811
    etag = body.pop("etag", None) or _part(env, who, **ref)["etag"]
    return env.as_(who).post("/api/inbox/decisions", json={**ref, "verb": verb, "etag": etag, **body})


def _written(env, user):  # noqa: F811
    project, q = _a4_written_by(env, user)
    return project, q, {"task": f"rfp:{project['id']}", "key": str(q["id"])}


def _status(env, project):  # noqa: F811
    return _q(env.as_("bob").get(f"/api/rfp/projects/{project['id']}").json(), "RFP!A4")["status"]


def _ids(env, who, side):  # noqa: F811
    return [t["id"] for t in env.as_(who).get("/api/inbox").json()[side]]


def test_a_document_is_shown_also_when_the_answer_repeats_it():
    document = RfpSourceOut(kind="document", quote="No derivatives.", file="policy.pdf", document_id=7, title="Policy", page=4)
    entry = RfpSourceOut(kind="entry", quote="No derivatives.", file="library.xlsx")
    quotes = rfp_answers._quotes("No derivatives. ", [document, entry], ["Policy", "Library"])
    assert [q.model_dump() for q in quotes] == [{"text": "No derivatives.", "place": "Page 4", "src": "/api/rfp/documents/7/file", "title": "Policy", "page": 4}]


def test_the_author_waits_and_somebody_else_approves(env):  # noqa: F811
    project, _, ref = _written(env, "bob")
    assert ref["task"] in _ids(env, "bob", "waiting") and ref["task"] in _ids(env, "carol", "you")
    own = _part(env, "bob", **ref)
    assert own["buttons"] == [] and own["note"] == "You wrote this. A second person decides."
    assert {"title": "Answer", "lines": [NO_DERIVATIVES]} in _part(env, "carol", **ref)["sections"]
    out = _decide(env, "carol", "approve", ref).json()
    assert (out["label"], out["reopen"]) == ("Approved", True)
    [row] = env.as_("carol").get("/api/inbox/done").json()["rows"]
    assert (row["label"], row["at"]) == ("Approved", out["at"])
    assert env.as_("carol").post("/api/inbox/reopen", json={**ref, "at": out["at"]}).status_code == 204
    assert _status(env, project) == "edited"
    assert [e.status for e in _entries()] == ["retired"]
    assert env.as_("carol").get("/api/inbox/done").json()["rows"] == []


def test_a_reopen_puts_the_renewed_library_entry_back(env):  # noqa: F811
    project, _, ref = _written(env, "alice")
    env.as_("carol").post(_url(project, {"id": ref["key"]}, "/approve"), json={"confirmed_flags": []})
    [entry] = _entries()
    second, _, again = _written(env, "alice")  # the same question and answer: its approval renews the entry
    assert _decide(env, "bob", "approve", again).status_code == 200
    assert [e.owner for e in _entries()] == ["bob"]
    assert env.as_("bob").post("/api/inbox/reopen", json=again).status_code == 204
    assert [(e.owner, e.status, e.review_by) for e in _entries()] == [("carol", "active", entry.review_by)]
    assert (_status(env, project), _status(env, second)) == ("approved", "edited")


def test_a_reopen_leaves_a_later_approval_alone(env):  # AC-24c  # noqa: F811
    project, q, ref = _written(env, "alice")
    assert _decide(env, "bob", "approve", ref).status_code == 200
    env.as_("alice").put(_url(project, q), json={"answer": "No derivatives at all."})
    assert env.as_("carol").post(_url(project, q, "/approve"), json={"confirmed_flags": []}).status_code == 200
    r = env.as_("bob").post("/api/inbox/reopen", json=ref)
    assert (r.status_code, r.json()["detail"]) == (409, "Already used elsewhere. Change it in Agent ARP.")
    assert _status(env, project) == "approved"


def test_an_edit_before_the_approval_is_stored_is_409(env, monkeypatch):  # AC-28c for an answer  # noqa: F811
    project, q, ref = _written(env, "alice")
    before = rfp_answers.rfp.before_approval

    def meanwhile(*args):
        env.as_("alice").put(_url(project, q), json={"answer": "Something else."})
        env.as_("bob")
        return before(*args)

    monkeypatch.setattr(rfp_answers.rfp, "before_approval", meanwhile)
    r = _decide(env, "bob", "approve", ref)
    assert (r.status_code, r.json()["detail"]) == (409, STALE)
    assert _status(env, project) == "edited" and _entries() == []


def test_an_answer_sent_back_returns_when_it_is_edited(env):  # noqa: F811
    project, q, ref = _written(env, "alice")
    assert _decide(env, "bob", "send_back", ref).json()["detail"] == "Write a reason"
    assert _decide(env, "bob", "send_back", ref, reason="Name the policy").json()["label"] == "Sent back"
    assert ref["task"] not in _ids(env, "carol", "you")
    env.as_("alice").put(_url(project, q), json={"answer": "No. See the policy."})
    assert ref["task"] in _ids(env, "carol", "you")


def test_a_send_back_is_taken_back(env):  # noqa: F811
    _, _, ref = _written(env, "alice")
    out = _decide(env, "bob", "send_back", ref, reason="Name the policy").json()
    assert env.as_("bob").post("/api/inbox/reopen", json={**ref, "at": out["at"]}).status_code == 204
    assert ref["task"] in _ids(env, "bob", "you")
