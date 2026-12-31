"""`arp ontology export` (spec ontology-three-layers, slice 3): three Turtle files that parse, map and validate."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from arp.cli.ontology import ontology_app
from arp.db.engine import get_engine

rdflib = pytest.importorskip("rdflib")
pyshacl = pytest.importorskip("pyshacl")

ARP = rdflib.Namespace("urn:arp:ontology:")
RR = rdflib.Namespace("http://www.w3.org/ns/r2rml#")
SH = rdflib.Namespace("http://www.w3.org/ns/shacl#")
CODE = "from pathlib import Path; from arp.domains.data_hub.public import export_ontology; export_ontology(Path({!r}))"


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    directory = tmp_path_factory.mktemp("ontology") / "D"
    result = CliRunner().invoke(ontology_app, ["export", str(directory)])
    assert result.exit_code == 0, result.output
    return directory, result


def _graph(directory, name):
    g = rdflib.Graph()
    g.parse(directory / name, format="turtle")
    return g


def test_export_writes_three_files_without_a_database(exported):  # AC-21
    directory, result = exported
    assert result.stdout.splitlines() == [f"wrote {directory}/{n}" for n in ("ontology.ttl", "mapping.ttl", "rules.ttl")]
    assert all(len(_graph(directory, n)) for n in ("ontology.ttl", "mapping.ttl", "rules.ttl"))


def test_the_ontology_file_has_every_kind_with_its_definition(exported):  # AC-22
    g = _graph(exported[0], "ontology.ttl")
    classes = [c for c in g.subjects(rdflib.RDF.type, rdflib.OWL.Class) if isinstance(c, rdflib.URIRef)]
    assert len(classes) == 30 and all(str(c).startswith("urn:arp:ontology:") for c in classes)
    assert str(g.value(ARP.Company, rdflib.RDFS.comment)) == "A company ARP keeps in its company list, with one id across all sources."


def test_the_ontology_file_has_the_relations_of_v1_with_their_ends(exported):  # AC-23
    g = _graph(exported[0], "ontology.ttl")
    assert len(list(g.subjects(rdflib.RDF.type, rdflib.OWL.ObjectProperty))) == 42
    assert (g.value(ARP.MEASURES, rdflib.RDFS.domain), g.value(ARP.MEASURES, rdflib.RDFS.range)) == (ARP.Fact, ARP.Field)
    assert (ARP.DEPENDS_ON, rdflib.RDF.type, rdflib.OWL.ObjectProperty) not in g


def test_the_mapping_file_has_a_map_per_kind_and_relation_with_a_query(exported):  # AC-35, AC-36
    g = _graph(exported[0], "mapping.ttl")
    assert len(list(g.subjects(rdflib.RDF.type, RR.TriplesMap))) == 78

    company = [m for m in g.subjects(rdflib.RDF.type, RR.TriplesMap) if (g.value(m, RR.subjectMap), RR["class"], ARP.Company) in g]
    assert len(company) == 1
    assert str(g.value(g.value(company[0], RR.subjectMap), RR.template)) == "urn:arp:data:Company:{id}"
    measures = [m for m in g.subjects(rdflib.RDF.type, RR.TriplesMap)
                if g.value(g.value(m, RR.predicateObjectMap), RR.predicate) == ARP.MEASURES]
    assert len(measures) == 1
    pom = g.value(measures[0], RR.predicateObjectMap)
    assert str(g.value(g.value(measures[0], RR.subjectMap), RR.template)) == "urn:arp:data:Fact:{from_id}"
    assert str(g.value(g.value(pom, RR.objectMap), RR.template)) == "urn:arp:data:Field:{to_field_id}"


def test_every_query_of_the_mapping_file_runs(exported, pg):  # AC-24
    with get_engine(pg).begin() as conn:
        for cid in ("00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b"):
            conn.execute(text("insert into companies (id, name) values (:i, 'Co')"), {"i": cid})
    g = _graph(exported[0], "mapping.ttl")
    with get_engine(pg).connect() as conn:
        for tm in g.subjects(rdflib.RDF.type, RR.TriplesMap):
            query = str(g.value(g.value(tm, RR.logicalTable), RR.sqlQuery))
            rows = conn.execute(text(query)).all()
            if (g.value(tm, RR.subjectMap), RR["class"], ARP.Company) in g:
                assert len(rows) == 2


def _results(rules, data):
    conforms, results, _ = pyshacl.validate(data, shacl_graph=rules, inference="none")
    found = [(r, results.value(r, SH.focusNode), results.value(r, SH.resultSeverity), str(results.value(r, SH.resultMessage)))
             for r in results.subjects(rdflib.RDF.type, SH.ValidationResult)]
    assert conforms == (not found)
    return found


def _data(*facts):
    """`facts`: (node name, kind, {predicate: value}) as a small data graph."""
    g = rdflib.Graph()
    for name, kind, properties in facts:
        node = rdflib.URIRef(f"urn:arp:data:{kind}:{name}")
        g.add((node, rdflib.RDF.type, ARP[kind]))
        for predicate, value in properties.items():
            g.add((node, ARP[predicate], value if isinstance(value, rdflib.term.Node) else rdflib.Literal(value)))
    return g


def test_a_fact_without_source_or_citation_breaks_a_shape(exported):  # AC-25
    rules = _graph(exported[0], "rules.ttl")
    (_, focus, severity, message), = _results(rules, _data(
        ("f1", "Fact", {}), ("f2", "Fact", {"source_id": 7, "unit": "EUR"})))
    assert str(focus).endswith("Fact:f1") and severity == SH.Violation and message == "A fact names a document or a data source."


def test_a_unit_that_starts_with_in_breaks_a_shape(exported):  # AC-26
    rules = _graph(exported[0], "rules.ttl")
    (_, _, _, message), = _results(rules, _data(("f1", "Fact", {"source_id": 7, "unit": "In €m"})))
    assert message == 'A unit is written without "in".'


def test_a_link_to_a_node_without_a_class_breaks_a_shape(exported):  # AC-37
    rules = _graph(exported[0], "rules.ttl")
    stray = rdflib.URIRef("urn:arp:data:Field:t_x")
    (_, _, _, message), = _results(rules, _data(("f1", "Fact", {"source_id": 7, "MEASURES": stray})))
    assert message == "Both ends of a relation exist."


def test_a_company_without_sector_is_a_warning(exported):  # AC-38
    rules = _graph(exported[0], "rules.ttl")
    (_, _, severity, message), = _results(rules, _data(("c1", "Company", {"official_id": "L1"})))
    assert severity == SH.Warning and message == "A company has a sector."


def test_two_runs_write_the_same_bytes_whatever_the_hash_seed(exported, tmp_path):  # AC-27
    for seed in ("1", "2"):
        subprocess.run([sys.executable, "-c", CODE.format(str(tmp_path / seed))], check=True,
                       env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True)
    for name in ("ontology.ttl", "mapping.ttl", "rules.ttl"):
        assert (tmp_path / "1" / name).read_bytes() == (tmp_path / "2" / name).read_bytes() == (exported[0] / name).read_bytes()


def test_without_the_rdf_extra_nothing_is_written(tmp_path, monkeypatch):  # AC-28
    monkeypatch.setitem(sys.modules, "rdflib", None)
    result = CliRunner().invoke(ontology_app, ["export", str(tmp_path / "D")])
    assert result.exit_code == 1 and result.stderr.strip() == 'ontology export needs the rdf extra: pip install "arp[rdf]"'
    assert not (tmp_path / "D").exists()
