"""`arp ontology export`: the ontology as three Turtle files (spec ontology-three-layers, slice 3).

`ontology.ttl` says what things are (OWL), `mapping.ttl` where they live (R2RML), `rules.ttl` which rules hold (SHACL).
All three are written from the code, never read back. Needs the optional `rdf` extra (`rdflib`), imported when an export
runs. Two runs of the same code write the same bytes: blank nodes get names made from their place in the file.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

from arp.domains.data_hub.ontology.rules import RULES, Rule
from arp.platform.semantic.ontology import NOT_IN_V1, EntityKind, RelationKind, build_ontology
from arp.platform.semantic.ontology_storage import KINDS, RELATIONS

ONTOLOGY_NS = "urn:arp:ontology:"
DATA_NS = "urn:arp:data:"
R2RML_NS = "http://www.w3.org/ns/r2rml#"
SHACL_NS = "http://www.w3.org/ns/shacl#"
FILES = ("ontology.ttl", "mapping.ttl", "rules.ttl")
MISSING_EXTRA = 'ontology export needs the rdf extra: pip install "arp[rdf]"'


class MissingRdfExtra(RuntimeError):
    """The `rdf` extra is not installed."""


class _Turtle:
    """One graph with the helpers the three files share."""

    def __init__(self, rdflib, prefixes: dict[str, str]) -> None:
        self.rdflib = rdflib
        self.graph = rdflib.Graph()
        for prefix, namespace in prefixes.items():
            self.graph.bind(prefix, namespace)
        self.rdf, self.rdfs, self.owl = rdflib.RDF, rdflib.RDFS, rdflib.OWL
        self.arp = rdflib.Namespace(ONTOLOGY_NS)

    def add(self, subject, predicate, obj) -> None:
        self.graph.add((subject, predicate, obj if isinstance(obj, self.rdflib.term.Node) else self.rdflib.Literal(obj)))

    def blank(self, *place):
        return self.rdflib.BNode("n" + hashlib.sha1("|".join(map(str, place)).encode()).hexdigest()[:10])

    def list(self, place: str, items: list):
        """An RDF list of `items`; returns its first node."""
        head = self.rdf.nil
        for i in reversed(range(len(items))):
            node = self.blank(place, i)
            self.add(node, self.rdf.first, items[i])
            self.add(node, self.rdf.rest, head)
            head = node
        return head

    def text(self, comments: list[str]) -> str:
        header = "".join(f"# {line}\n" if line else "#\n" for line in comments)
        return header + "\n" + self.graph.serialize(format="turtle")


def _v1_relations():
    return [r for r in build_ontology(value_chain_built=True).relation_kinds if r.unavailable_reason != NOT_IN_V1]


def ontology_size() -> tuple[int, int]:
    """(entity kinds, relation kinds) that `ontology.ttl` describes."""
    return len(build_ontology(value_chain_built=True).entity_kinds), len({r.kind for r in _v1_relations()})


def _one_line(sql: str) -> str:
    return " ".join(sql.split())


# --- ontology.ttl (OWL) -------------------------------------------------------------------------------------------


def _class_of(t: _Turtle, place: str, kinds: list[EntityKind]):
    """The class of one kind, or the union of several."""
    if len(kinds) == 1:
        return t.arp[kinds[0].value]
    union = t.blank(place, "union")
    t.add(union, t.rdf.type, t.owl.Class)
    t.add(union, t.owl.unionOf, t.list(f"{place}|list", [t.arp[k.value] for k in kinds]))
    return union


def _ontology_text(rdflib) -> str:
    t = _Turtle(rdflib, {"arp": ONTOLOGY_NS, "owl": str(rdflib.OWL), "rdfs": str(rdflib.RDFS)})
    spec = build_ontology(value_chain_built=True)
    for entity in spec.entity_kinds:
        iri = t.arp[entity.kind.value]
        t.add(iri, t.rdf.type, t.owl.Class)
        t.add(iri, t.rdfs.label, entity.kind.value)
        t.add(iri, t.rdfs.comment, entity.definition)
    ends: dict[RelationKind, tuple[set[EntityKind], set[EntityKind]]] = defaultdict(lambda: (set(), set()))
    definitions = {}
    for relation in _v1_relations():
        ends[relation.kind][0].add(relation.from_kind)
        ends[relation.kind][1].add(relation.to_kind)
        definitions[relation.kind] = relation.definition
    for kind, (domain, range_) in ends.items():
        iri = t.arp[kind.value]
        t.add(iri, t.rdf.type, t.owl.ObjectProperty)
        t.add(iri, t.rdfs.label, kind.value)
        t.add(iri, t.rdfs.comment, definitions[kind])
        t.add(iri, t.rdfs.domain, _class_of(t, f"{kind.value}|domain", sorted(domain)))
        t.add(iri, t.rdfs.range, _class_of(t, f"{kind.value}|range", sorted(range_)))
    for attribute in sorted({a for storage in KINDS.values() for a in storage.attributes}):
        t.add(t.arp[attribute], t.rdf.type, t.owl.DatatypeProperty)
        t.add(t.arp[attribute], t.rdfs.label, attribute)
    return t.text(["The kinds of ARP and how they relate: what things are (OWL).",
                   "Written by `arp ontology export` from arp/platform/semantic/ontology.py; change it there."])


# --- mapping.ttl (R2RML) ------------------------------------------------------------------------------------------


def _template(kind: EntityKind, columns: tuple[str, ...], prefix: str) -> str:
    return f"{DATA_NS}{kind.value}:" + "/".join(f"{{{prefix}{c}}}" for c in columns)


def _mapping_text(rdflib) -> str:
    rr = rdflib.Namespace(R2RML_NS)
    t = _Turtle(rdflib, {"arp": ONTOLOGY_NS, "rr": R2RML_NS, "map": "urn:arp:map:"})
    maps = rdflib.Namespace("urn:arp:map:")

    def triples_map(name: str, sql: str, subject_template: str):
        tm = maps[name]
        t.add(tm, t.rdf.type, rr.TriplesMap)
        table, subject = t.blank(name, "table"), t.blank(name, "subject")
        t.add(tm, rr.logicalTable, table)
        t.add(table, rr.sqlQuery, _one_line(sql))
        t.add(tm, rr.subjectMap, subject)
        t.add(subject, rr.template, subject_template)
        return tm, subject

    def predicate_object(tm, place: str, predicate, column: str | None, template: str | None) -> None:
        pom, obj = t.blank(place, "pom"), t.blank(place, "object")
        t.add(tm, rr.predicateObjectMap, pom)
        t.add(pom, rr.predicate, predicate)
        t.add(pom, rr.objectMap, obj)
        t.add(obj, rr.column if column else rr.template, column or template)

    left_out = []
    for kind, storage in KINDS.items():
        if storage.sql is None:
            left_out.append(f"{kind.value}: {storage.not_stored}")
            continue
        tm, subject = triples_map(kind.value, storage.sql, _template(kind, storage.key, ""))
        t.add(subject, getattr(rr, "class"), t.arp[kind.value])
        for attribute in storage.attributes:
            predicate_object(tm, f"{kind.value}|{attribute}", t.arp[attribute], attribute, None)
    for relation in _v1_relations():
        storage = RELATIONS[(relation.kind, relation.from_kind, relation.to_kind)]
        if storage.sql is None:
            left_out.append(f"{relation.kind.value}: {storage.not_stored}")
            continue
        name = f"{relation.kind.value}:{relation.from_kind.value}:{relation.to_kind.value}"
        tm, _ = triples_map(name, storage.sql, _template(relation.from_kind, KINDS[relation.from_kind].key, "from_"))
        predicate_object(tm, name, t.arp[relation.kind.value], None,
                         _template(relation.to_kind, KINDS[relation.to_kind].key, "to_"))
    return t.text([
        "Where the things of ARP live: one SQL query for each kind and each relation (R2RML, https://www.w3.org/TR/r2rml/).",
        "Written by `arp ontology export` from arp/platform/semantic/ontology_storage.py; change it there.",
        "A relation's own attributes are not mapped: a plain triple cannot carry them.",
        "",
        "Not mapped, because Postgres does not hold them:",
        *(f"  {line}" for line in left_out),
    ])


# --- rules.ttl (SHACL) --------------------------------------------------------------------------------------------


class _Shapes:
    """The SHACL shapes of the rules."""

    def __init__(self, rdflib) -> None:
        self.rdflib = rdflib
        self.sh = rdflib.Namespace(SHACL_NS)
        self.t = _Turtle(rdflib, {"arp": ONTOLOGY_NS, "sh": SHACL_NS, "shape": "urn:arp:shape:"})
        self.names = rdflib.Namespace("urn:arp:shape:")

    def node_shape(self, name: str, rule: Rule, kind: EntityKind):
        shape = self.names[name]
        self.t.add(shape, self.t.rdf.type, self.sh.NodeShape)
        self.t.add(shape, self.sh.targetClass, self.t.arp[kind.value])
        self.report(shape, rule)
        return shape

    def report(self, shape, rule: Rule) -> None:
        self.t.add(shape, self.sh.message, rule.message)
        self.t.add(shape, self.sh.severity, self.sh.Violation if rule.level == "violation" else self.sh.Warning)

    def property_shape(self, shape, place: str, rule: Rule, path):
        prop = self.t.blank(place)
        self.t.add(shape, self.sh.property, prop)
        self.t.add(prop, self.sh.path, path)
        self.report(prop, rule)
        return prop

    def either(self, shape, place: str, constraint, values: list) -> None:
        """`shape` holds when at least one of the `values` fits the constraint: an `sh:or` of shapes."""
        members = []
        for i, value in enumerate(values):
            member = self.t.blank(place, "or", i)
            constraint(member, i, value)
            members.append(member)
        self.t.add(shape, self.sh["or"], self.t.list(f"{place}|or", members))

    def needs(self, rule: Rule) -> None:
        shape = self.node_shape(rule.id, rule, rule.kind)
        paths = [self.t.arp[n] for n in (*rule.needs, *rule.skip)]  # a node with an attribute to skip conforms
        if len(paths) == 1:
            prop = self.property_shape(shape, f"{rule.id}|need", rule, paths[0])
            self.t.add(prop, self.sh.minCount, self.rdflib.Literal(1))
            return

        def at_least_one(member, i, path) -> None:
            prop = self.t.blank(rule.id, "or", i, "property")
            self.t.add(member, self.sh.property, prop)
            self.t.add(prop, self.sh.path, path)
            self.t.add(prop, self.sh.minCount, self.rdflib.Literal(1))

        self.either(shape, rule.id, at_least_one, paths)

    def not_matching(self, rule: Rule) -> None:
        attribute, pattern = rule.not_matching
        shape = self.node_shape(rule.id, rule, rule.kind)

        def plain(owner) -> None:
            prop = self.property_shape(owner, f"{rule.id}|pattern", rule, self.t.arp[attribute])
            negated = self.t.blank(rule.id, "not")
            self.t.add(prop, self.sh["not"], negated)
            self.t.add(negated, self.sh.pattern, pattern)
            self.t.add(negated, self.sh.flags, "i")

        if not rule.skip:
            plain(shape)
            return

        def skipped_or_plain(member, _i, skip) -> None:
            if skip is None:
                plain(member)
                return
            prop = self.t.blank(rule.id, "skip", skip)
            self.t.add(member, self.sh.property, prop)
            self.t.add(prop, self.sh.path, self.t.arp[skip])
            self.t.add(prop, self.sh.minCount, self.rdflib.Literal(1))

        self.either(shape, rule.id, skipped_or_plain, [*rule.skip, None])

    def link_ends(self, rule: Rule) -> None:
        targets: dict[EntityKind, dict[RelationKind, set[EntityKind]]] = defaultdict(lambda: defaultdict(set))
        for relation in _v1_relations():
            entry = (relation.kind, relation.from_kind, relation.to_kind)
            if RELATIONS[entry].sql and KINDS[relation.from_kind].sql and KINDS[relation.to_kind].sql:
                targets[relation.from_kind][relation.kind].add(relation.to_kind)
        for from_kind, by_relation in targets.items():
            shape = self.node_shape(f"{rule.id}:{from_kind.value}", rule, from_kind)
            for relation_kind, to_kinds in by_relation.items():
                place = f"{rule.id}|{from_kind.value}|{relation_kind.value}"
                prop = self.property_shape(shape, place, rule, self.t.arp[relation_kind.value])
                classes = [self.t.arp[k.value] for k in sorted(to_kinds)]
                if len(classes) == 1:
                    self.t.add(prop, self.sh["class"], classes[0])
                else:
                    self.either(prop, place, lambda member, _i, cls: self.t.add(member, self.sh["class"], cls), classes)


def _rules_text(rdflib) -> str:
    shapes = _Shapes(rdflib)
    for rule in RULES:
        if rule.kind is None:
            shapes.link_ends(rule)
        elif rule.not_matching:
            shapes.not_matching(rule)
        else:
            shapes.needs(rule)
    return shapes.t.text([
        "The rules the stored data of ARP must follow (SHACL), the same as `arp ontology check` counts.",
        "Written by `arp ontology export` from arp/domains/data_hub/ontology/rules.py; change it there.",
        "link_ends_exist is only half here: it checks the class of the end a link points to. A link whose from-end is",
        "missing cannot be written as a shape, `arp ontology check` finds it.",
        "The rules of `arp theme-graph check` are not repeated here: see arp/domains/rd_lab/theme_graph_shapes.ttl.",
    ])


# --- the command ---------------------------------------------------------------------------------------------------


def export_ontology(directory: Path) -> list[Path]:
    """Writes the three files into `directory` (created when missing) and returns their paths. Nothing is created
    when the `rdf` extra is missing."""
    try:
        import rdflib
    except ImportError as exc:
        raise MissingRdfExtra(MISSING_EXTRA) from exc
    texts = (_ontology_text(rdflib), _mapping_text(rdflib), _rules_text(rdflib))
    directory.mkdir(parents=True, exist_ok=True)
    paths = [directory / name for name in FILES]
    for path, text in zip(paths, texts, strict=True):
        path.write_text(text, encoding="utf-8", newline="\n")
    return paths
