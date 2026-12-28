"""Starts a theme graph and proposes nodes for the tests. No route does this, the Theme Builder and the CLI do; the
answer reads like an HTTP answer, so a test checks a refused proposal the way it checks a refused request."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from arp.api import deps
from arp.api.main import app
from arp.domains.rd_lab.theme_graph import ThemeGraphError, add_node, init_graph, load_taxonomy
from arp.domains.rd_lab.theme_graph_models import NodeIn
from arp.schemas.taxonomy import Taxonomy
from tests.conftest import PRINCIPAL


class Answer:
    def __init__(self, status_code: int, body: Any) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> Any:
        return self._body


def _answer(write, taxonomy_id: str, version: int) -> Answer:
    try:
        taxonomy = load_taxonomy(app.dependency_overrides[deps.get_taxonomy_store](), taxonomy_id, version)
        return Answer(201, write(taxonomy).model_dump(mode="json"))
    except ThemeGraphError as e:
        return Answer(e.status_code, {"detail": str(e)})
    except ValidationError as e:
        return Answer(422, {"detail": e.errors()})


def start_graph(taxonomy_id: str, version: int = 1) -> Answer:
    def write(taxonomy: Taxonomy):
        return init_graph(taxonomy, PRINCIPAL.user_id)

    return _answer(write, taxonomy_id, version)


def propose_node(taxonomy_id: str, version: int = 1, **fields: Any) -> Answer:
    def write(taxonomy: Taxonomy):
        return add_node(taxonomy, NodeIn(**fields))

    return _answer(write, taxonomy_id, version)


def open_items(graph: dict) -> list[dict]:
    """The proposed nodes, edges and entries of a read graph."""
    return [item for kind in ("nodes", "edges", "entries") for item in graph[kind] if item["status"] == "proposed"]
