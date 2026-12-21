from __future__ import annotations

from datetime import date

from arp.db.companies import normalise_identifier  # noqa: F401  (re-export)
from arp.db.log_rows import LogRows
from arp.schemas.issuer import IdentifierMap


class IdentifierMapStore:
    """External identifiers per issuer, the rows of log `identifier_map` in Postgres `app_log_rows`."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self._log = LogRows(dsn, "identifier_map")

    def add(self, row: IdentifierMap) -> None:
        self._log.append(row.model_dump(mode="json"))

    def replace(self, rows: list[IdentifierMap]) -> None:
        self._log.replace([row.model_dump(mode="json") for row in rows])

    def rows(self) -> list[IdentifierMap]:
        return [IdentifierMap.model_validate(r) for r in self._log.rows()]

    def resolve(self, scheme: str, value: str, *, on: str | None = None) -> list[str]:
        day = on or date.today().isoformat()
        want = normalise_identifier(scheme, value)
        keys: list[str] = []
        for r in self.rows():
            if r.scheme != scheme or normalise_identifier(scheme, r.value) != want:
                continue
            if (r.valid_from and day < r.valid_from) or (r.valid_to and day >= r.valid_to):
                continue
            if r.issuer_key not in keys:
                keys.append(r.issuer_key)
        return keys

    def rows_for(self, issuer_key: str) -> list[IdentifierMap]:
        return [r for r in self.rows() if r.issuer_key == issuer_key]
