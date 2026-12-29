"""`arp discover registers`: one small request to each register in use, one line each."""

from __future__ import annotations

from datetime import date

from arp.config import Settings
from arp.discovery.registers import CHECKS
from arp.discovery.registers.client import RegisterSession


async def check_registers(settings: Settings, today: date | None = None) -> list[tuple[bool, str]]:
    """`(ok, line)` for each register in use, in the order of the setting."""
    session = RegisterSession(settings)
    lines: list[tuple[bool, str]] = []
    try:
        for register in settings.filing_register_names:
            lines += await CHECKS[register](session, today or date.today())
    finally:
        await session.aclose()
    return lines
