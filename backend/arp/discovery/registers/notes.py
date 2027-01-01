"""The note a filing register leaves on a company, worded as in spec national-filing-registers ("Note per company")."""

from __future__ import annotations

from arp.schemas.common import DocType
from arp.schemas.discovery import RegisterNote

REGISTER_LABELS = {
    "fr": "French register (AMF)",
    "br": "Brazilian register (CVM)",
    "jp": "Japanese register (EDINET)",
    "kr": "Korean register (OpenDART)",
}
REPORT_WORDS = {DocType.ANNUAL_REPORT_10K.value: "annual report", DocType.SUSTAINABILITY_REPORT.value: "sustainability report"}


def _status_text(status: int | str) -> str:
    """The word in brackets: the status the server gave, or why there was none."""
    return "no connection" if status == 0 else str(status)


def loaded(register: str, doc_type: str, day: str) -> RegisterNote:
    return RegisterNote(register=register, state="loaded", doc_type=doc_type,
                        message=f"{REGISTER_LABELS[register]}: {REPORT_WORDS[doc_type]} filed {day}.")


def listed(register: str, doc_type: str, title: str, day: str, why: int | str, link: str | None) -> RegisterNote:
    """A report the register lists but ARP could not load. `why` is a status code, 0 (no connection) or a text such as
    "no report in the file"."""
    return RegisterNote(
        register=register, state="listed", doc_type=doc_type, link=link,
        message=f"{REGISTER_LABELS[register]} lists “{title}”, filed {day}, but the download failed ({_status_text(why)}). "
                "Open it there and add the file by hand.")


def none(register: str, doc_type: str) -> RegisterNote:
    return RegisterNote(register=register, state="none", doc_type=doc_type,
                        message=f"{REGISTER_LABELS[register]}: no {REPORT_WORDS[doc_type]} filed in the last 18 months.")


def unavailable(register: str, status: int | str) -> RegisterNote:
    return RegisterNote(register=register, state="unavailable",
                        message=f"{REGISTER_LABELS[register]} did not answer ({_status_text(status)}).")


def not_mapped(register: str, isin: str) -> RegisterNote:
    return RegisterNote(register=register, state="not_mapped", message=f"{REGISTER_LABELS[register]}: no company found for ISIN {isin}.")


def needs_key(register: str, setting: str) -> RegisterNote:
    return RegisterNote(register=register, state="needs_key", message=f"{REGISTER_LABELS[register]} needs a key: set {setting}.")


def key_refused(register: str, setting: str) -> RegisterNote:
    return RegisterNote(register=register, state="key_refused", message=f"{REGISTER_LABELS[register]} refused the key in {setting}.")


def code_unknown(register: str, status: int | str) -> RegisterNote:
    """OpenFIGI, which turns an ISIN into the Japanese stock code, did not answer."""
    return RegisterNote(register=register, state="unavailable",
                        message=f"{REGISTER_LABELS[register]}: OpenFIGI did not answer ({_status_text(status)}), so the company code is unknown.")
