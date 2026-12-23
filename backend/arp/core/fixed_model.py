"""The rule that a setting names a fixed model version: `<model>-latest` changes under a run without a new release."""

from __future__ import annotations

from collections.abc import Iterable

from arp.core.errors import ClientInputError


def refuse_latest(names: Iterable[object]) -> None:
    """Raises for the first model name that ends in `-latest`; anything that is not text is skipped."""
    for name in names:
        if isinstance(name, str) and name.endswith("-latest"):
            raise ClientInputError(f"Use a fixed model version, not {name}.")
