"""Engagement case studies, slice 2 over HTTP and the database (spec engagement-case-studies): the files and the collection."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.config import get_settings
from arp.reporting.standard import one_page_docx, one_page_pdf, one_page_pptx
from arp.reporting.standard.one_page_check import pages_of
from tests.case_study_helpers import make_x_in_db
from tests.test_case_studies_api import (
    ANALYST,
    APPROVER,
    VIEWER,
    as_,
    link_register,
    path,
    seed_scope1,
)


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))
    get_settings.cache_clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


COLLECTION = "/api/stewardship/case-studies/collection"
FORMATS = ("pptx", "docx", "pdf")


def file(client, issue, fmt, *, who=VIEWER, anonymous=False, draft=False, company="alpha"):
    as_(client, who)
    return client.get(path(issue, company, f"/file?format={fmt}&anonymous={str(anonymous).lower()}&draft={str(draft).lower()}"))


def collect(client, items, fmt="pptx", who=VIEWER):
    as_(client, who)
    return client.post(COLLECTION, json={"items": [{"issue_id": i, "anonymous": a} for i, a in items], "format": fmt})


def text_of(data: bytes, fmt: str) -> str:
    pages, outside = pages_of(data, fmt)
    return "\n".join([*pages, *outside])


def page_count(data: bytes, fmt: str) -> int:
    return len(pages_of(data, fmt)[0])


def released(client, pg, **kw) -> str:
    issue = make_x_in_db(pg, **kw)
    company = kw.get("company_id", "alpha")
    assert release_as(client, issue, company).status_code == 200
    return issue


def release_as(client, issue, company, anonymous=False):
    as_(client, APPROVER)
    sha = client.get(path(issue, company)).json()["anonymous" if anonymous else "named"]["content_sha256"]
    return client.post(
        path(issue, company, "/release"), json={"content_sha256": sha, "anonymous": anonymous, "identity_checked": True}
    )


@pytest.mark.parametrize("fmt", FORMATS)
def test_a_released_case_study_is_one_page_with_its_texts_ac63_64(client, pg, fmt):
    issue = released(client, pg)
    res = file(client, issue, fmt)
    assert res.status_code == 200 and res.headers["content-disposition"] == f'attachment; filename="case-study-alpha.{fmt}"'
    text = text_of(res.content, fmt)
    assert all(t in text for t in ("Alpha Steel AG", "Set a 2030 target", "Target of 30 % published."))
    assert page_count(res.content, fmt) == 1


@pytest.mark.parametrize("fmt", FORMATS)
def test_an_unreleased_case_study_has_no_file_but_a_draft_ac65_66_67(client, pg, fmt):
    issue = make_x_in_db(pg)
    assert file(client, issue, fmt).status_code == 404
    assert file(client, issue, fmt, who=VIEWER, draft=True).status_code == 403
    draft = file(client, issue, fmt, who=ANALYST, draft=True)
    assert draft.status_code == 200 and "Draft, not released" in text_of(draft.content, fmt)


@pytest.mark.parametrize("fmt", FORMATS)
def test_an_anonymous_file_names_nobody_ac68(client, pg, fmt):
    issue = make_x_in_db(pg)
    link_register(pg)
    assert release_as(client, issue, "alpha", anonymous=True).status_code == 200
    res = file(client, issue, fmt, anonymous=True)
    assert res.status_code == 200, res.text[:600]
    assert res.headers["content-disposition"] == f'attachment; filename="case-study.{fmt}"'
    text = text_of(res.content, fmt)
    assert "Alpha" not in text and "DE000A0TEST1" not in text and "Steel company" in text
    assert file(client, issue, fmt, anonymous=False).status_code == 404  # only the anonymous slot is released


def test_a_renderer_that_writes_the_name_into_the_notes_gives_no_anonymous_file_ac69(client, pg, monkeypatch):
    issue = make_x_in_db(pg)
    assert release_as(client, issue, "alpha", anonymous=True).status_code == 200
    real = one_page_pptx.render

    def leaking(sheets, title, author="ARP"):
        from pptx import Presentation

        prs = Presentation(io.BytesIO(real(sheets, title, author)))
        prs.slides[0].notes_slide.notes_text_frame.text = "Alpha Steel AG"
        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()

    monkeypatch.setattr(one_page_pptx, "render", leaking)
    res = file(client, issue, "pptx", anonymous=True)
    assert (
        res.status_code == 409
        and "still names the company" in res.json()["detail"]
        and res.headers["content-type"].startswith("application/json")
    )


def test_the_figure_is_in_the_file_with_its_change_ac28(client, pg):
    issue = make_x_in_db(pg)
    company = link_register(pg)
    seed_scope1(pg, company, 2024, 100.0)
    seed_scope1(pg, company, 2026, 80.0, raw=(0.08, "kt"))
    as_(client, ANALYST).put(
        path(issue), json={"version": 0, "figure": {"field_id": "scope1", "year_from": 2024, "year_to": 2026}}
    )
    assert release_as(client, issue, "alpha").status_code == 200
    text = text_of(file(client, issue, "pptx").content, "pptx")
    assert all(t in text for t in ("100.0 t", "80.0 t", "-20.0 %", "3 figures checked against the data."))


def test_a_company_that_became_restricted_has_no_file_but_stays_released_ac78(client, pg):
    issue = released(client, pg)
    link_register(pg, restricted=True)
    assert file(client, issue, "pptx").status_code == 409
    assert as_(client, VIEWER).get(path(issue)).json()["named"]["released"] is not None


def test_a_collection_has_a_cover_a_contents_page_and_one_page_each_ac74_75(client, pg):
    x = released(client, pg, company_id="alpha", name="Alpha Steel AG")
    y = make_x_in_db(pg, company_id="beta", name="Beta Works AG")
    assert release_as(client, y, "beta", anonymous=True).status_code == 200
    y2 = make_x_in_db(pg, company_id="beta", name="Beta Works AG")
    assert release_as(client, y2, "beta", anonymous=True).status_code == 200
    z = released(client, pg, company_id="gamma", name="Gamma Mining AG")
    res = collect(client, [(x, False), (y, True), (z, False)])
    assert res.status_code == 200 and res.headers["content-disposition"] == 'attachment; filename="case-studies.pptx"'
    pages, _ = pages_of(res.content, "pptx")
    assert len(pages) == 5 and "Case studies" in pages[0] and "Contents" in pages[1]
    assert "Alpha Steel AG" in pages[2] and "Company A" in pages[3] and "Gamma Mining AG" in pages[4]
    assert "Beta" not in "\n".join(pages)
    both = pages_of(collect(client, [(y, True), (y2, True)]).content, "pptx")[0]
    assert len(both) == 4 and "Company A" in both[2] and "Company A" in both[3] and "Company B" not in "\n".join(both)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_a_collection_in_word_and_pdf_has_one_page_each(client, pg, fmt):
    a = released(client, pg, company_id="alpha")
    b = released(client, pg, company_id="beta", name="Beta Works AG")
    res = collect(client, [(a, False), (b, False)], fmt)
    assert res.status_code == 200 and page_count(res.content, fmt) == 4


def test_one_company_named_and_anonymous_is_refused_ac76(client, pg):
    a = make_x_in_db(pg)
    b = make_x_in_db(pg)
    assert release_as(client, a, "alpha").status_code == 200 and release_as(client, b, "alpha", anonymous=True).status_code == 200
    assert collect(client, [(a, False), (b, True)]).status_code == 422


def test_a_name_in_the_contents_line_of_an_anonymous_page_is_refused_ac77(client, pg, monkeypatch):
    named = released(client, pg, company_id="alpha")
    issue = make_x_in_db(pg, company_id="beta", name="Beta Works AG")
    assert release_as(client, issue, "beta", anonymous=True).status_code == 200
    from arp.domains.stewardiq.case_studies import files

    real = files.contents_line
    monkeypatch.setattr(files, "contents_line", lambda n, title: real(n, title + " Beta Works AG" if n == 2 else title))
    res = collect(client, [(named, False), (issue, True)])
    assert res.status_code == 409 and f"The anonymous file of {issue} still names the company" in res.json()["detail"]


def test_the_name_of_a_named_company_in_the_contents_does_not_refuse_an_anonymous_page_ac77(client, pg):
    named = released(client, pg, company_id="alpha")
    issue = make_x_in_db(pg, company_id="beta", name="Beta Works AG")
    assert release_as(client, issue, "beta", anonymous=True).status_code == 200
    assert collect(client, [(named, False), (issue, True)]).status_code == 200


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_a_name_in_the_properties_of_a_word_or_pdf_file_gives_no_anonymous_file_ac69(client, pg, monkeypatch, fmt):
    issue = make_x_in_db(pg)
    assert release_as(client, issue, "alpha", anonymous=True).status_code == 200
    module = one_page_docx if fmt == "docx" else one_page_pdf
    real = module.render

    def leaking(sheets, title, author="ARP"):
        return real(sheets, title, "Alpha Steel AG")

    monkeypatch.setattr(module, "render", leaking)
    res = file(client, issue, fmt, anonymous=True)
    assert res.status_code == 409 and f"The anonymous file of {issue} still names the company" in res.json()["detail"]


def test_a_file_asked_under_another_company_is_not_found(client, pg):
    issue = released(client, pg, company_id="alpha")
    assert file(client, issue, "pptx", company="beta").status_code == 404


def test_a_collection_with_a_restricted_company_or_an_unreleased_case_study_names_the_issue_ac79_80(client, pg):
    a = released(client, pg, company_id="alpha")
    b = make_x_in_db(pg, company_id="beta", name="Beta Works AG")
    never = collect(client, [(a, False), (b, False)])
    assert never.status_code == 409 and b in never.json()["detail"]
    c = released(client, pg, company_id="gamma", name="Gamma AG")
    link_register(pg, "gamma", restricted=True)
    restricted = collect(client, [(a, False), (c, False)])
    assert restricted.status_code == 409 and c in restricted.json()["detail"]


def test_a_collection_holds_one_to_fifty_case_studies_each_once_ac81_82(client, pg):
    issue = released(client, pg)
    assert collect(client, [(issue, False), (issue, False)]).status_code == 422
    assert collect(client, [(f"iss_{n}", False) for n in range(51)]).status_code == 422
    assert collect(client, []).status_code == 422
    assert collect(client, [("iss_nobody", False)]).status_code == 404


def test_a_viewer_downloads_a_collection_under_the_real_role_check_but_changes_nothing_ac81(client, pg):
    from arp.api.auth import authorize

    issue = released(client, pg, company_id="alpha")
    as_(client, VIEWER)
    app.dependency_overrides.pop(authorize, None)  # the real check: a POST needs an analyst, but for the collection
    assert collect(client, [(issue, False)]).status_code == 200
    assert client.put(path(issue), json={"version": 0, "texts": {"reason": "x"}}).status_code == 403
