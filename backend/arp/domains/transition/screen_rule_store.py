"""Reads and writes screen rules as `app_documents` (namespace `design_studio_screen_rules`, key `<rule_id>`); the rules
of a screen rule's life live in `screen_rules.py`."""

from __future__ import annotations

from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.transition import screen_rules as rules
from arp.domains.transition.store import Conflict, NotFound


class ScreenRuleStore:
    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, "design_studio_screen_rules")

    def list_all(self) -> list[dict]:
        """Newest first (`created_at` descending), ties by `rule_id` ascending."""
        docs = sorted((doc for _, doc in self.repo.list_items()), key=lambda d: d["rule_id"])
        return sorted(docs, key=lambda d: d["created_at"], reverse=True)

    def create(self, new: rules.ScreenRuleCreate, user: Principal) -> dict:
        if any(doc["name"].casefold() == new.name.casefold() for _, doc in self.repo.list_items()):
            raise Conflict("A screen rule with this name exists.")
        doc = rules.start(new, user)
        self.repo.put_if_absent(doc["rule_id"], doc)
        return doc

    def ratify(self, rule_id: str, user: Principal) -> dict:
        def updater(current: dict | None) -> dict:
            if current is None:
                raise NotFound(f"Unknown screen rule: {rule_id}.")
            return rules.ratify(current, user)

        return self.repo.update(rule_id, updater)

    def delete(self, rule_id: str) -> None:
        deleted = self.repo.delete_if(rule_id, rules.deletable)
        if deleted is None:
            raise NotFound(f"Unknown screen rule: {rule_id}.")
        if not deleted:
            raise Conflict("A ratified rule cannot be deleted.")

    def known(self, rule_id: str) -> bool:
        return self.repo.exists(rule_id)
