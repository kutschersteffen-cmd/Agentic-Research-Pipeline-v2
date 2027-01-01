# ruff: noqa: F811  (the fixtures are imported from the France tests)
"""Slice 2 of spec national-filing-registers: the Brazilian register (AC-30..38, AC-40, AC-42)."""

import io
import shutil
import zipfile
from datetime import date, timedelta
from pathlib import Path

from typer.testing import CliRunner

from arp.cli import app as cli_app
from arp.config import get_settings
from arp.discovery.registers.brazil import CODES_URL, FILINGS_URL
from tests.pdf_fixtures import FILLER, make_pdf
from tests.test_filing_registers_france import Registers, client, flow, notes, reg, search  # noqa: F401

ISIN = "BRPETRACNPR6"  # root PETR
CNPJ = "33.000.167/0001-01"
YEAR = date.today().year
IPE_HEAD = "CNPJ_Companhia;Nome_Companhia;Codigo_CVM;Data_Referencia;Categoria;Tipo;Especie;Assunto;Data_Entrega;Tipo_Apresentacao;Protocolo_Entrega;Versao;Link_Download"
LINK = "https://rad.example.test/{}"
STATEMENTS, REPORT = "Demonstrações Financeiras Anuais Completas", "Relatório Anual"
SUSTAIN = "Relatório de Sustentabilidade"


def ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def ipe(cnpj: str, period_ago: int, category: str, kind: str, name: str, filed_ago: int = 30, version: int = 1, subject: str = "") -> str:
    return f"{cnpj};Petrobras;9512;{ago(period_ago)};{category};{kind};;{subject};{ago(filed_ago)};AP - Apresentação;{name[:-4]};{version};{LINK.format(name)}"


def archive(member: str, lines: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(member, "\n".join(lines).encode("latin-1"))
    return buf.getvalue()


def lists(reg: Registers, filings: list[str], codes: list[tuple[str, str]] = ((CNPJ, "PETR4"),), year: int = YEAR) -> None:
    reg.folder.joinpath(f"ipe{year}.zip").write_bytes(archive(f"ipe_cia_aberta_{year}.csv", [IPE_HEAD, *filings]))
    reg.folder.joinpath(f"fca{year}.zip").write_bytes(
        archive(f"fca_cia_aberta_valor_mobiliario_{year}.csv", ["CNPJ_Companhia;Valor_Mobiliario;Codigo_Negociacao", *[f"{c};Ações;{t}" for c, t in codes]]))
    reg.answers[FILINGS_URL.format(year=year)] = {"status": 200, "file": f"ipe{year}.zip"}
    reg.answers[CODES_URL.format(year=year)] = {"status": 200, "file": f"fca{year}.zip"}


def pdf(reg: Registers, tmp_path: Path, name: str, status: int = 200) -> None:
    reg.folder.joinpath(name).write_bytes(make_pdf(tmp_path / name, ["Petrobras Annual Report", FILLER], n_pages=2).read_bytes())
    reg.answers[LINK.format(name)] = {"status": status, "headers": {"content-type": "application/pdf"}, "file": name}


def empty_year(reg: Registers, year: int) -> None:
    for template in (FILINGS_URL, CODES_URL):
        reg.answers[template.format(year=year)] = {"status": 404}


def company(client, isin: str = ISIN, cid: str = "pet") -> str:
    return flow(client, f"Petrobras,{cid},{isin}\n", year=YEAR - 1)


def test_both_reports_are_loaded(client, reg, pg, tmp_path):  # AC-30
    lists(reg, [ipe(CNPJ, 60, "Dados Econômico-Financeiros", STATEMENTS, "dfp.pdf", subject="DFP 2025"),
                ipe(CNPJ, 70, SUSTAIN, "Relatório", "sust.pdf", subject="Sustentabilidade 2025")])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "dfp.pdf")
    pdf(reg, tmp_path, "sust.pdf")
    reg.save()
    view = search(client, pg, company(client))
    assert sorted((f["doc_type"], f["source"]) for f in view["files"]) == [("10-K", "filings"), ("sustainability_report", "filings")]
    assert [n["state"] for n in notes(view, "PET")] == ["loaded", "loaded"]


def test_a_refusing_report_server_lists_both_reports(client, reg, pg, tmp_path):  # AC-31
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "dfp.pdf", subject="DFP 2025"), ipe(CNPJ, 70, SUSTAIN, "Relatório", "sust.pdf", subject="Sust 2025")])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "dfp.pdf", status=403)
    reg.save()
    view = search(client, pg, company(client))
    assert view["files"] == []
    found = notes(view, "PET")
    assert [(n["state"], n["link"]) for n in found] == [("listed", LINK.format("dfp.pdf")), ("listed", LINK.format("sust.pdf"))]
    assert found[0]["message"] == (f"Brazilian register (CVM) lists “DFP 2025”, filed {ago(30)}, but the download failed (403). "
                                   "Open it there and add the file by hand.")
    assert [c["url"] for c in reg.calls() if c["url"].startswith("https://rad.example.test")] == [LINK.format("dfp.pdf")]


def test_two_companies_ask_a_refusing_server_once(client, reg, pg, tmp_path):  # AC-32
    other = "33.000.167/0001-99"
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "a.pdf"), ipe(other, 60, "Dados", STATEMENTS, "b.pdf")], [(CNPJ, "PETR4"), (other, "VALE3")])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "a.pdf", status=403)
    reg.save()
    view = flow(client, f"Petrobras,pet,{ISIN}\nVale,val,BRVALEACNOR0\n", year=YEAR - 1)
    view = search(client, pg, view)
    assert {n["state"] for n in view["register_notes"] if n["doc_type"] == "10-K"} == {"listed"}
    assert len([c for c in reg.calls() if c["url"].startswith("https://rad.example.test")]) == 1


def test_the_highest_version_wins(client, reg, pg, tmp_path):  # AC-33
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "v1.pdf", version=1), ipe(CNPJ, 60, "Dados", STATEMENTS, "v2.pdf", version=2)])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "v1.pdf")
    pdf(reg, tmp_path, "v2.pdf")
    reg.save()
    search(client, pg, company(client))
    assert LINK.format("v2.pdf") in [c["url"] for c in reg.calls()] and LINK.format("v1.pdf") not in [c["url"] for c in reg.calls()]


def test_an_annual_report_goes_before_statements_of_the_same_date_and_not_before_newer_ones(client, reg, pg, tmp_path):  # AC-34, AC-42
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "dfp.pdf"), ipe(CNPJ, 60, "Dados", REPORT, "ra.pdf"),
                ipe(CNPJ, 60 + 365, "Dados", REPORT, "old.pdf")])
    empty_year(reg, YEAR - 1)
    for name in ("dfp.pdf", "ra.pdf", "old.pdf"):
        pdf(reg, tmp_path, name)
    reg.save()
    search(client, pg, company(client))
    asked = [c["url"] for c in reg.calls()]
    assert LINK.format("ra.pdf") in asked and LINK.format("dfp.pdf") not in asked and LINK.format("old.pdf") not in asked


def test_an_unknown_or_shared_root_is_not_mapped(client, reg, pg):  # AC-35
    lists(reg, [], [("11.111.111/0001-11", "PETR3"), ("22.222.222/0001-22", "PETR4")])
    empty_year(reg, YEAR - 1)
    reg.save()
    view = flow(client, f"Shared,sh,{ISIN}\nNobody,no,BRZZZZACNOR0\n", year=YEAR - 1)
    view = search(client, pg, view)
    assert [n["message"] for n in view["register_notes"]] == [
        f"Brazilian register (CVM): no company found for ISIN {ISIN}.", "Brazilian register (CVM): no company found for ISIN BRZZZZACNOR0."]


def test_the_lists_are_asked_once_and_kept(client, reg, pg):  # AC-36
    codes = [(f"1{i}.000.000/0001-00", f"AAA{i}3") for i in range(3)]
    lists(reg, [], codes)
    empty_year(reg, YEAR - 1)
    reg.answers[FILINGS_URL.format(year=YEAR - 1)] = {"status": 200, "file": f"ipe{YEAR}.zip"}  # four files that exist
    reg.answers[CODES_URL.format(year=YEAR - 1)] = {"status": 200, "file": f"fca{YEAR}.zip"}
    reg.save()
    fid = flow(client, "".join(f"C{i},c{i},BRAAA{i}ACNOR0\n" for i in range(3)), year=YEAR - 1)
    search(client, pg, fid)
    search(client, pg, fid)
    asked = [c["url"] for c in reg.calls()]
    assert sorted(asked) == sorted([FILINGS_URL.format(year=y) for y in (YEAR, YEAR - 1)] + [CODES_URL.format(year=y) for y in (YEAR, YEAR - 1)])
    assert [w["seconds"] for w in reg.calls("register_wait")] == [10.0, 10.0, 10.0]


def test_last_years_lists_are_used_when_this_years_are_missing(client, reg, pg, tmp_path):  # AC-37
    lists(reg, [ipe(CNPJ, 100, "Dados", STATEMENTS, "dfp.pdf")], year=YEAR - 1)
    empty_year(reg, YEAR)
    pdf(reg, tmp_path, "dfp.pdf")
    reg.save()
    view = search(client, pg, company(client))
    assert [f["doc_type"] for f in view["files"]] == ["10-K"]


def test_a_page_instead_of_a_pdf_is_listed(client, reg, pg):  # AC-38
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "page.pdf", subject="DFP")])
    empty_year(reg, YEAR - 1)
    reg.answers[LINK.format("page.pdf")] = {"status": 200, "headers": {"content-type": "text/html"}, "body": "<html>erro</html>"}
    reg.save()
    view = search(client, pg, company(client))
    [note] = [n for n in notes(view, "PET") if n["doc_type"] == "10-K"]
    assert note["state"] == "listed" and "(no report in the file)" in note["message"] and view["files"] == []


def test_the_check_command(reg, tmp_path, monkeypatch):  # AC-40
    monkeypatch.setenv("ARP_FILING_REGISTERS", "br")
    from arp.config import get_settings
    get_settings.cache_clear()
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "dfp.pdf")])
    reg.answers[LINK.format("dfp.pdf")] = {"status": 403}
    reg.save()
    result = CliRunner().invoke(cli_app, ["discover", "registers"])
    assert result.exit_code == 1
    assert result.output.splitlines() == ["Brazilian register (CVM): ok", "Brazilian register (CVM), reports: refused (403)"]
    pdf(reg, tmp_path, "dfp.pdf")
    reg.save()
    good = CliRunner().invoke(cli_app, ["discover", "registers"])
    assert (good.exit_code, good.output.splitlines()) == (0, ["Brazilian register (CVM): ok", "Brazilian register (CVM), reports: ok"])
    get_settings.cache_clear()


def test_a_page_does_not_delete_the_good_report_of_the_same_subject(client, reg, pg, tmp_path):  # AC-38
    lists(reg, [ipe(CNPJ, 90, "Dados", STATEMENTS, "first.pdf", subject="DFP")])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "first.pdf")
    reg.save()
    fid = company(client)
    [first] = search(client, pg, fid)["files"]
    lists(reg, [ipe(CNPJ, 90, "Dados", STATEMENTS, "first.pdf", subject="DFP"), ipe(CNPJ, 30, "Dados", STATEMENTS, "page.pdf", subject="DFP")])
    reg.answers[LINK.format("page.pdf")] = {"status": 200, "headers": {"content-type": "application/pdf"}, "body": "<html>erro</html>"}
    reg.save()
    session_cache = Path(get_settings().cache_dir) / "registers"
    shutil.rmtree(session_cache, ignore_errors=True)  # the kept lists are from the first run
    view = search(client, pg, fid)
    assert [f["filename"] for f in view["files"]] == [first["filename"]]


def test_a_year_that_ended_on_31_march_passes_step_2(client, reg, pg, tmp_path):  # AC-30
    ended = (date.today() - date(YEAR, 3, 31)).days  # Data_Referencia 31 March of the year after the expected one
    lists(reg, [ipe(CNPJ, ended, "Dados", STATEMENTS, "dfp.pdf", filed_ago=0)])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "dfp.pdf")
    reg.save()
    [file] = search(client, pg, company(client))["files"]
    assert (file["check"], file["passes"]) == (f"✓ Petrobras, {YEAR}", True)


def test_a_list_that_is_a_zip_without_the_list_is_unavailable(client, reg, pg):  # AC-9
    lists(reg, [])
    reg.folder.joinpath(f"ipe{YEAR}.zip").write_bytes(archive("other.csv", ["a;b"]))
    empty_year(reg, YEAR - 1)
    reg.save()
    view = search(client, pg, company(client))
    assert [n["message"] for n in notes(view, "PET")] == ["Brazilian register (CVM) did not answer (no connection)."]


async def test_a_search_that_wants_neither_report_asks_nothing(tmp_path):  # AC-36
    import httpx

    from arp.config import Settings
    from arp.discovery.registers import brazil
    from arp.discovery.registers.client import RegisterSession
    from arp.schemas.common import DocType

    asked = []

    def handler(request):
        asked.append(str(request.url))
        return httpx.Response(500)

    session = RegisterSession(Settings(cache_dir=tmp_path), transport=httpx.MockTransport(handler))
    result = await brazil.fetch(session, None, ISIN, [DocType.PROXY_DEF14A], date.today(), {})
    assert asked == [] and result.notes == [] and result.documents == []
    await session.aclose()


def test_the_check_command_says_what_went_wrong(reg, monkeypatch):  # AC-40
    monkeypatch.setenv("ARP_FILING_REGISTERS", "br")
    get_settings.cache_clear()
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "dfp.pdf")])
    reg.answers[LINK.format("dfp.pdf")] = {"status": 0}
    reg.save()
    assert CliRunner().invoke(cli_app, ["discover", "registers"]).output.splitlines()[-1] == "Brazilian register (CVM), reports: no connection"
    reg.answers[LINK.format("dfp.pdf")] = {"status": 200, "headers": {"content-type": "text/html"}, "body": "<html>erro</html>"}
    reg.save()
    assert CliRunner().invoke(cli_app, ["discover", "registers"]).output.splitlines()[-1] == "Brazilian register (CVM), reports: not a PDF"
    reg.folder.joinpath(f"ipe{YEAR}.zip").write_bytes(b"<html>maintenance</html>")
    reg.save()
    result = CliRunner().invoke(cli_app, ["discover", "registers"])
    assert (result.exit_code, result.output.strip()) == (1, "Brazilian register (CVM) did not answer (no connection).")
    get_settings.cache_clear()


def test_a_subject_with_two_years_is_stored_under_the_year_of_the_period(client, reg, pg, tmp_path):  # AC-30
    from arp.db.doc_identity import reporting_year

    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, "dfp.pdf", subject="DFP 2024-2025")])
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "dfp.pdf")
    reg.save()
    [file] = search(client, pg, company(client))["files"]
    assert reporting_year(file["filename"], "") == (date.today() - timedelta(days=60)).year


def test_a_title_with_one_year_keeps_it_whatever_the_reference_date(client, reg, pg, tmp_path):  # AC-30
    from arp.db.doc_identity import reporting_year

    lists(reg, [ipe(CNPJ, 5, "Dados", REPORT, "ra.pdf", subject="Relatório Anual 2025")])  # B3: the company typed the filing day
    empty_year(reg, YEAR - 1)
    pdf(reg, tmp_path, "ra.pdf")
    reg.save()
    [file] = search(client, pg, company(client))["files"]
    assert reporting_year(file["filename"], "") == 2025


def test_a_list_damaged_inside_is_not_kept(client, reg, pg):  # AC-36
    lists(reg, [ipe(CNPJ, 60, "Dados", STATEMENTS, f"f{i}.pdf", subject=f"DFP {i}") for i in range(400)])
    path = reg.folder / f"ipe{YEAR}.zip"
    data = bytearray(path.read_bytes())
    data[len(data) // 2:len(data) // 2 + 40] = b"\x00" * 40  # the stream is broken, the directory is not
    path.write_bytes(bytes(data))
    empty_year(reg, YEAR - 1)
    reg.save()
    view = search(client, pg, company(client))
    assert [n["message"] for n in notes(view, "PET")] == ["Brazilian register (CVM) did not answer (no connection)."]
    assert not list((Path(get_settings().cache_dir) / "registers").glob("*.bin"))  # nothing unreadable is kept


def test_a_year_in_the_pdf_beats_the_reference_date_in_the_name(client, reg, pg, tmp_path):  # AC-30
    from arp.db.doc_identity import reporting_year

    lists(reg, [ipe(CNPJ, 5, "Dados", STATEMENTS, "s.pdf")])  # the company typed the filing day as the reference date
    empty_year(reg, YEAR - 1)
    front = f"Petrobras Demonstracoes financeiras em 31 de dezembro de {YEAR - 1}"
    reg.folder.joinpath("s.pdf").write_bytes(make_pdf(tmp_path / "s.pdf", [front, FILLER], n_pages=2).read_bytes())
    reg.answers[LINK.format("s.pdf")] = {"status": 200, "headers": {"content-type": "application/pdf"}, "file": "s.pdf"}
    reg.save()
    [file] = search(client, pg, company(client))["files"]
    assert file["check"] == f"✓ Petrobras, {YEAR - 1}" and reporting_year(file["filename"], front) == YEAR - 1
    assert reporting_year(file["filename"], "") == YEAR - 1  # the name alone says it too
