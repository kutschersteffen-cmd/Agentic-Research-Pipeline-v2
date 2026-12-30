"""Company logos (spec company-logos): the folder, the load, the query and what a merge does with them. All pictures are drawn here."""

from __future__ import annotations

import base64
import csv
import io
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import event
from sqlalchemy.engine import Engine
from typer.testing import CliRunner

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.cli import app as cli
from arp.db.companies import merge
from arp.db.models import Company, CompanyIdentifier
from arp.db.session import transaction
from arp.domains.data_hub.changes import merge_companies, undo_change
from arp.domains.data_hub.logos import COLUMNS

ISIN_A, CIK_B, ISIN_C = "DE0007236101", "0000320193", "US5949181045"
A, B, C = uuid4(), uuid4(), uuid4()


def webp(colour: str = "red", size: tuple[int, int] = (56, 56), kind: str = "WEBP") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, kind)
    return out.getvalue()


def row(file: str = "a.webp", **cells: str) -> dict[str, str]:
    return dict.fromkeys(COLUMNS, "") | {"file": file, "name": "x", "wide": "false", "source_url": "drawn", "fetched_on": "2026-12-30"} | cells


def write(folder: Path, rows: list[dict[str, str]], pictures: dict[str, bytes], columns: list[str] = COLUMNS) -> Path:
    (folder / "logos").mkdir(parents=True, exist_ok=True)
    with (folder / "logos.csv").open("w", encoding="utf-8", newline="") as file:
        lines = csv.DictWriter(file, columns, extrasaction="ignore")
        lines.writeheader()
        lines.writerows(rows)
    for name, data in pictures.items():
        (folder / "logos" / name).write_bytes(data)
    return folder


ROWS = [row(isin=ISIN_A), row("b.webp", cik=CIK_B, wide="true"), row("c.webp", isin="FR0000000000")]
PICTURES = {"a.webp": webp("red"), "b.webp": webp("blue"), "c.webp": webp("green")}


@pytest.fixture
def companies(pg):
    with transaction(pg) as s:
        s.add_all([Company(id=A, name="Alpha Energy AG"), Company(id=B, name="Beta Holdings Inc"), Company(id=C, name="The Gamma Group plc")])
        s.flush()
        s.add_all(CompanyIdentifier(company_id=company, scheme=scheme, value=value) for company, scheme, value in [
            (A, "ISIN", ISIN_A), (B, "CIK", CIK_B.lstrip("0")), (C, "ISIN", ISIN_C), (A, "UNIVERSE", "ALPHA_OLD")])
    return pg


@pytest.fixture
def folder(tmp_path) -> Path:
    return write(tmp_path / "F", ROWS, PICTURES)


def load(folder: Path, *options: str):
    return CliRunner().invoke(cli, ["db", "logos", "load", str(folder), *options])


def last_line(folder: Path, *options: str) -> str:
    done = load(folder, *options)
    assert done.exit_code == 0, done.output
    return done.stdout.splitlines()[-1]


def ask(*refs) -> dict:
    response = TestClient(app).post("/api/company-logos/query", json={"companies": [str(r) for r in refs]})
    assert response.status_code == 200, response.text
    return response.json()["logos"]


def picture_of(ref) -> bytes:
    head, data = ask(ref)[str(ref)]["image"].split(",")
    assert head == "data:image/webp;base64"
    return base64.b64decode(data)


def test_a_load_makes_the_table_equal_to_the_folder(companies, folder):  # AC-1 to AC-3, AC-16
    assert last_line(folder) == "2 new, 0 changed, 0 unchanged, 0 removed, 1 without a company, 0 left out"
    assert last_line(folder) == "0 new, 0 changed, 2 unchanged, 0 removed, 1 without a company, 0 left out"
    assert picture_of(A) == PICTURES["a.webp"]

    write(folder, [ROWS[0], ROWS[2]], {"a.webp": webp("black")})
    assert last_line(folder) == "0 new, 1 changed, 0 unchanged, 1 removed, 1 without a company, 0 left out"
    assert picture_of(A) == webp("black")
    assert ask(B) == {}


def test_a_dry_run_counts_and_changes_nothing(companies, folder):  # AC-4, AC-5
    assert last_line(folder, "--dry-run") == "Dry run: 2 new, 0 changed, 0 unchanged, 0 removed, 1 without a company, 0 left out"
    assert ask(A) == {}
    last_line(folder)
    write(folder, [ROWS[0]], {"a.webp": webp("black")})
    assert last_line(folder, "--dry-run") == "Dry run: 0 new, 1 changed, 0 unchanged, 1 removed, 0 without a company, 0 left out"
    assert picture_of(A) == PICTURES["a.webp"] and ask(B)


def test_a_fault_in_a_later_row_changes_nothing(companies, folder):  # AC-6, AC-7
    last_line(folder)
    write(folder, [ROWS[0], row("gone.webp", cik=CIK_B)], {"a.webp": webp("black")})
    done = load(folder)
    assert done.exit_code == 1
    assert done.stderr.strip() == "logos.csv line 3: gone.webp is missing"
    assert picture_of(A) == PICTURES["a.webp"]


LARGE = PICTURES["a.webp"] + bytes(20_001 - len(PICTURES["a.webp"]))


@pytest.mark.parametrize(("cells", "picture", "reason"), [
    ({"isin": ""}, webp(), "no identifier"),
    ({"isin": "", "cik": "000"}, webp(), "no identifier"),
    ({"file": "../a.webp"}, webp(), "bad file name"),
    ({}, webp(kind="PNG"), "a.webp is not WebP"),
    ({}, webp()[:60], "a.webp is not WebP"),
    ({}, LARGE, "a.webp is larger than 20000 bytes"),
    ({}, webp(size=(200, 60)), "a.webp is not 56 x 56 px"),
    ({"fetched_on": "30.12.2026"}, webp(), "bad date"),
    ({"fetched_on": "20261230"}, webp(), "bad date"),
    ({"wide": "yes"}, webp(), "wide is not true or false"),
    ({"isin": "", "file": "../a.webp", "wide": "yes"}, webp(), "no identifier"),  # the first fault counts
])
def test_each_fault_is_named_with_its_line(companies, tmp_path, cells, picture, reason):  # AC-8
    done = load(write(tmp_path, [row(isin=ISIN_A) | cells], {"a.webp": picture}))
    assert done.exit_code == 1
    assert done.stderr.strip() == f"logos.csv line 2: {reason}"


def test_a_folder_without_the_list_or_with_another_head_is_refused(companies, tmp_path):  # AC-9, AC-10
    done = load(tmp_path)
    assert (done.exit_code, done.stderr.strip()) == (1, f"No logos.csv in {tmp_path}")
    done = load(write(tmp_path, ROWS, PICTURES, [c for c in COLUMNS if c != "wide"]))
    assert (done.exit_code, done.stderr.strip()) == (1, "logos.csv: wrong columns")


def test_a_row_of_two_companies_and_a_second_row_of_one_are_left_out(companies, tmp_path):  # AC-11, AC-12
    write(tmp_path, [row(isin=f"{ISIN_A} {ISIN_C}")], PICTURES)
    assert last_line(tmp_path) == "0 new, 0 changed, 0 unchanged, 0 removed, 0 without a company, 1 left out"
    assert ask(A, C) == {}
    write(tmp_path, [row(isin=ISIN_A), row("b.webp", isin=ISIN_A)], PICTURES)
    assert last_line(tmp_path) == "1 new, 0 changed, 0 unchanged, 0 removed, 0 without a company, 1 left out"
    assert picture_of(A) == PICTURES["a.webp"]


def test_the_isin_decides_before_the_cik(companies, tmp_path):  # AC-13
    write(tmp_path, [row(isin=ISIN_A, cik=CIK_B)], PICTURES)
    last_line(tmp_path)
    assert picture_of(A) and ask(B) == {}
    write(tmp_path, [row(isin="FR0000000000", cik=CIK_B)], PICTURES)  # an ISIN nobody has decides nothing
    last_line(tmp_path)
    assert picture_of(B) and ask(A) == {}


def test_a_company_is_found_by_every_ref_a_screen_holds(companies, folder):  # AC-14, AC-15
    last_line(folder)
    found = ask(A, ISIN_A, B, C, "nobody", "alpha_old")
    assert found.keys() == {str(A), ISIN_A, str(B), "alpha_old"}
    assert found[str(A)]["image"] == found[ISIN_A]["image"] == found["alpha_old"]["image"]
    assert [ref for ref, logo in found.items() if logo["wide"]] == [str(B)]


def test_a_query_takes_1_to_100_refs_and_a_signed_in_person(companies):  # AC-17, AC-18
    client = TestClient(app)
    for count in (0, 101):
        assert client.post("/api/company-logos/query", json={"companies": ["x"] * count}).status_code == 422
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer", roles=[])
    assert client.post("/api/company-logos/query", json={"companies": ["x"]}).status_code == 200


@pytest.mark.parametrize(("with_logo", "colour"), [({A, C}, "red"), ({C}, "black")])
def test_a_merge_keeps_the_logo_of_the_one_that_stays_or_takes_the_others(companies, tmp_path, with_logo, colour):  # AC-19, AC-20, AC-42
    pictures = {"a.webp": webp("red"), "c.webp": webp("black")}
    write(tmp_path, [r for c, r in [(A, row(isin=ISIN_A)), (C, row("c.webp", isin=ISIN_C))] if c in with_logo], pictures)
    last_line(tmp_path)
    with transaction(companies) as s:
        merge(s, A, C)
    assert picture_of(A) == picture_of(C) == webp(colour)


@pytest.mark.parametrize("after", [None, [], [row(isin=ISIN_A), row("c.webp", isin=ISIN_C)]])
def test_a_merge_can_be_undone_whatever_was_loaded_since(companies, tmp_path, after):
    pictures = {"a.webp": webp("red"), "c.webp": webp("black")}
    last_line(write(tmp_path, [row("c.webp", isin=ISIN_C)], pictures))
    ana = Principal(user_id="ana", name="Ana", role="analyst")
    with transaction(companies) as s:
        change_id = merge_companies(s, A, C, ana).change_id
    if after is not None:
        last_line(write(tmp_path, after, pictures))
    with transaction(companies) as s:
        undo_change(s, change_id, ana)
    assert ask(A, C) == {}  # initials, never the logo of the other company
    last_line(write(tmp_path, [row(isin=ISIN_A), row("c.webp", isin=ISIN_C)], pictures))
    assert (picture_of(A), picture_of(C)) == (webp("red"), webp("black"))


def test_1_and_100_refs_take_the_same_number_of_statements(companies):  # AC-43
    ids = [UUID(int=n) for n in range(1, 101)]
    with transaction(companies) as s:
        s.add_all(Company(id=i, name=f"Company {i}") for i in ids)
        s.flush()
        s.add_all(CompanyIdentifier(company_id=i, scheme="ISIN", value=f"XS{i.int:010d}") for i in ids)
    statements: list[str] = []

    def note(_conn, _cursor, statement, *_rest) -> None:
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        counts = []
        for refs in ([ids[0]], ids, [f"XS{i.int:010d}" for i in ids], ["nobody"]):
            statements.clear()
            ask(*refs)
            counts.append(len(statements))
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    assert len(set(counts)) == 1 and counts[0] <= 5, counts
