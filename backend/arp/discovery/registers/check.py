"""`arp discover registers`: one small request to each register in use, one line each."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import arp.discovery.registers.notes as notes
from arp.config import Settings
from arp.discovery.registers import japan
from arp.discovery.registers.client import KEYED, RegisterSession
from arp.discovery.registers.result import Stop


def _yesterday(offset_hours: int) -> str:
    return (datetime.now(UTC).astimezone(timezone(timedelta(hours=offset_hours))) - timedelta(days=1)).date().isoformat()


CHECK_URLS = {
    "fr": lambda: "https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/flux-amf-new-prod/records?limit=1",
    "jp": lambda: f"{japan.API}/documents.json?date={_yesterday(9)}&type=2",  # yesterday in Tokyo
}


async def _check(session: RegisterSession, register: str) -> tuple[bool, str]:
    try:
        if register in KEYED and not session.key(register):
            raise Stop(notes.needs_key(register, KEYED[register][3]))
        status, response = await session.get(register, CHECK_URLS[register]())
        if register == "jp":
            japan.check_answer(session, status, response)
        elif status != 200:
            raise Stop(notes.unavailable(register, status))
    except Stop as stop:
        return False, stop.note.message
    return True, f"{notes.REGISTER_LABELS[register]}: ok"


async def check_registers(settings: Settings) -> list[tuple[bool, str]]:
    """`(ok, line)` for each register in use, in the order of the setting."""
    session = RegisterSession(settings)
    try:
        return [await _check(session, register) for register in settings.filing_register_names]
    finally:
        await session.aclose()
