from __future__ import annotations

from datetime import date

from arp.db.companies import normalise_identifier  # noqa: F401  (re-export)
from arp.db.log_rows import LogRows
from arp.schemas.issuer import IdentifierMap


class IdentifierIndex:
    """The identifier map's rows that are valid on one day, by (scheme, normalised value)."""

    def __init__(self, rows: list[IdentifierMap], day: str) -> None:
        self._keys: dict[tuple[str, str], list[str]] = {}
        for r in rows:
            if (r.valid_from and day < r.valid_from) or (r.valid_to and day >= r.valid_to):
                continue
            keys = self._keys.setdefault((r.scheme, normalise_identifier(r.scheme, r.value)), [])
            if r.issuer_key not in keys:
                keys.append(r.issuer_key)

    def resolve(self, scheme: str, value: str) -> list[str]:
        """The issuer keys holding the identifier, in row order."""
        return list(self._keys.get((scheme, normalise_identifier(scheme, value)), []))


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

    def index(self, on: str | None = None) -> IdentifierIndex:
        """The rows valid on `on` (today), read once: look up many identifiers without reading the master again."""
        return IdentifierIndex(self.rows(), on or date.today().isoformat())

    def resolve(self, scheme: str, value: str, *, on: str | None = None) -> list[str]:
        return self.index(on).resolve(scheme, value)

    def rows_for(self, issuer_key: str) -> list[IdentifierMap]:
        return [r for r in self.rows() if r.issuer_key == issuer_key]
