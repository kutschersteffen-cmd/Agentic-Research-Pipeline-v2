"""Reads and writes framework versions as `app_documents` (namespace `design_studio_frameworks`, key
`<framework_id>@<version>`); the rules live in `frameworks.py`. Each change locks its own document, so a framework's
open version is kept unique by the key: two callers that both start version n+1 collide on it."""

from __future__ import annotations

from collections.abc import Callable

from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.transition import frameworks as rules
from arp.domains.transition.frameworks import CLIMATE_ID, version_key
from arp.domains.transition.store import Conflict, Invalid, NotFound

# (taxonomy_id, taxonomy_version) -> does Theme Lab know it
TaxonomyKnown = Callable[[str, int | None], bool]
# rule_id -> does the screen rule store know it
RuleKnown = Callable[[str], bool]


class FrameworkStore:
    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, "design_studio_frameworks")

    def seed(self) -> None:
        self.repo.put_if_absent(version_key(CLIMATE_ID, 1), rules.seed_document())

    def versions(self, framework_id: str) -> list[dict]:
        found = [doc for _, doc in self.repo.list_items() if doc["framework_id"] == framework_id]
        return sorted(found, key=lambda doc: doc["version"])

    def get(self, framework_id: str, version: int | None = None) -> dict:
        if version is not None:
            doc = self.repo.get(version_key(framework_id, version))
        else:
            doc = (self.versions(framework_id) or [None])[-1]
        if doc is None:
            raise NotFound(f"Unknown framework: {framework_id}.")
        return doc

    def list_latest(self) -> list[dict]:
        by_framework: dict[str, list[dict]] = {}
        for _, doc in self.repo.list_items():
            by_framework.setdefault(doc["framework_id"], []).append(doc)
        latest = [rules.summary(max(docs, key=lambda d: d["version"]), docs) for docs in by_framework.values()]
        return sorted(latest, key=lambda doc: doc["name"].casefold())

    def _check_name(self, name: str, own_framework_id: str | None) -> None:
        for doc in self.list_latest():
            if doc["name"].casefold() == name.casefold() and doc["framework_id"] != own_framework_id:
                raise Conflict("A framework with this name exists.")

    def _check_theme(self, theme: dict, taxonomy_known: TaxonomyKnown) -> None:
        taxonomy_id = theme.get("taxonomy_id")
        if theme["source"] == "theme_lab" and not (taxonomy_id and taxonomy_known(taxonomy_id, theme.get("taxonomy_version"))):
            raise Invalid(f"Unknown Theme Lab theme: {taxonomy_id}.")

    def _clean_rules(self, rule_ids: list[str], already: list[str], rule_known: RuleKnown | None) -> list[str]:
        """The ids without duplicates. One new to the framework must be a known screen rule. One the framework already
        holds is dropped when its (draft) rule has been deleted since: it could not be shown or removed any more."""
        kept = []
        for rule_id in dict.fromkeys(rule_ids):
            if rule_known is None or rule_known(rule_id):
                kept.append(rule_id)
            elif rule_id not in already:
                raise Invalid(f"Unknown screen rule: {rule_id}.")
        return kept

    def create(self, sent: dict, user: Principal, taxonomy_known: TaxonomyKnown, rule_known: RuleKnown | None = None) -> dict:
        theme = sent.get("theme", {"source": "blank"})
        self._check_theme(theme, taxonomy_known)
        if "rule_ids" in sent:
            sent = {**sent, "rule_ids": self._clean_rules(sent["rule_ids"], [], rule_known)}
        copied = None
        if theme["source"] == "copy":
            try:
                copied = self.get(theme.get("framework_id") or "", theme.get("version"))
            except NotFound:
                raise Invalid(f"Unknown framework to copy: {theme.get('framework_id')}.") from None
        self._check_name(sent["name"], None)
        doc = rules.start(sent, user, copied)
        self.repo.put_if_absent(version_key(doc["framework_id"], 1), doc)
        return doc

    def _change(self, framework_id: str, version: int, change: Callable[[dict], dict]) -> dict:
        def updater(current: dict | None) -> dict:
            if current is None:
                raise NotFound(f"Unknown framework version: {framework_id} v{version}.")
            return change(current)

        return self.repo.update(version_key(framework_id, version), updater)

    def edit(self, framework_id: str, version: int, patch: dict, user: Principal, taxonomy_known: TaxonomyKnown,
             rule_known: RuleKnown | None = None) -> dict:
        def change(doc: dict) -> dict:
            changed = rules.edit(doc, patch, user)
            if "rule_ids" in patch:
                changed["rule_ids"] = self._clean_rules(changed["rule_ids"], doc["rule_ids"], rule_known)
            if "theme" in patch:
                self._check_theme(changed["theme"], taxonomy_known)
            if "name" in patch:
                self._check_name(changed["name"], framework_id)
            return changed

        return self._change(framework_id, version, change)

    def submit(self, framework_id: str, version: int, user: Principal, known_schemas: set[str]) -> dict:
        return self._change(framework_id, version, lambda doc: rules.submit(doc, user, known_schemas))

    def send_back(self, framework_id: str, version: int, user: Principal) -> dict:
        return self._change(framework_id, version, lambda doc: rules.send_back(doc, user))

    def ratify(self, framework_id: str, version: int, user: Principal) -> dict:
        def change(doc: dict) -> dict:
            live = rules.ratify(doc, user)
            for other in self.versions(framework_id):
                if other["status"] == "live":
                    self.repo.put(version_key(framework_id, other["version"]), {**other, "status": "retired"})
            return live

        return self._change(framework_id, version, change)

    def new_version(self, framework_id: str, user: Principal) -> dict:
        doc = rules.next_version(self.get(framework_id), user)
        if not self.repo.put_if_absent(version_key(framework_id, doc["version"]), doc):
            raise Conflict("This framework already has an open version.")
        return doc

    def delete(self, framework_id: str, version: int, user: Principal) -> None:
        refused: Exception | None = None

        def allowed(doc: dict) -> bool:
            nonlocal refused
            refused = rules.deletable(doc, user)
            return refused is None

        if self.repo.delete_if(version_key(framework_id, version), allowed) is None:
            raise NotFound(f"Unknown framework version: {framework_id} v{version}.")
        if refused:
            raise refused
