"""nine-medium-ux-findings AC-77: the run reads a proxy statement of the year after the expected one."""

from tests.pdf_fixtures import FILLER, make_pdf
from tests.test_argus_start import _choose, _schema, calls, client, fid, run_store, settings  # noqa: F401 - fixtures and helpers


def test_run_reads_the_proxy_statement(client, fid, calls, settings, run_store, tmp_path):  # noqa: F811 - AC-77
    data = make_pdf(tmp_path / "sap.pdf", ["SAP SE Proxy Statement 2026", FILLER], n_pages=2).read_bytes()
    r = client.post(f"/api/argus/flows/{fid}/documents/upload", data={"company_id": "sap", "doc_type": "DEF-14A"},
                    files={"file": ("2026_proxy.pdf", data, "application/pdf")})
    assert r.status_code == 200, r.text
    [f] = [f for f in r.json()["files"] if f["company_id"] == "sap"]
    assert (f["check"], f["state"]) == ("✓ SAP SE, meeting in 2026", "kept")
    _choose(client, fid, _schema(settings, released=True))
    assert client.post(f"/api/argus/flows/{fid}/start").status_code == 200
    assert [c.company_id for c in calls[0][1].companies] == ["aapl", "msft", "sap"]
    assert run_store.get_input(calls[0][2]["run_id"], "only_documents")["sap"] == [f["content_key"]]
