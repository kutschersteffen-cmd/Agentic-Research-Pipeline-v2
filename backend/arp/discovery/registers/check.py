"""`arp discover registers`: one small request to each register in use, one line each."""

from __future__ import annotations

import arp.discovery.registers.notes as notes
from arp.config import Settings
from arp.discovery.registers.client import RegisterSession

CHECK_URLS = {"fr": "https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records?limit=1"}


async def check_registers(settings: Settings) -> list[tuple[bool, str]]:
    """`(ok, line)` for each register in use, in the order of the setting."""
    session = RegisterSession(settings)
    lines = []
    try:
        for register in settings.filing_register_names:
            status, _ = await session.get(register, CHECK_URLS[register])
            lines.append((True, f"{notes.REGISTER_LABELS[register]}: ok") if status == 200
                         else (False, notes.unavailable(register, status).message))
    finally:
        await session.aclose()
    return lines
