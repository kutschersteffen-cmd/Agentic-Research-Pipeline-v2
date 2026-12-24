"""What the calls to Outlook and Aladdin share: a token by client credentials, JSON in and out, and errors a person can read.
No error text names a URL, a key or what the other side answered."""

from __future__ import annotations

from typing import Any, NamedTuple

import httpx

TIMEOUT_S = 60


class RemoteError(Exception):
    """A call that failed; the text is fit for the page."""

    def __init__(self, text: str, status: int | None = None, refused: bool = False) -> None:
        super().__init__(text)
        self.status = status  # of the answer, when there was one
        self.refused = refused  # True: surely nothing was done. False: it may have been done and only the answer was lost


class Login(NamedTuple):
    url: str
    client_id: str
    client_secret: str
    scope: str


def _explained(status: int) -> str:
    if status in (400, 401):
        return "refused the sign-in"
    if status == 403:
        return "does not allow this app to do that"
    if status == 404:
        return "does not know this mailbox, entry or address"
    if status == 429:
        return "has had too many requests"
    return "answered with an error"


class Remote:
    """One system behind its name, as `Outlook`."""

    def __init__(self, name: str, client: httpx.Client | None = None) -> None:
        self.name = name
        self._http = client or httpx.Client(timeout=TIMEOUT_S)

    def token(self, login: Login) -> str:
        form = {"grant_type": "client_credentials", "client_id": login.client_id, "client_secret": login.client_secret, "scope": login.scope}
        try:
            token = self._send("POST", login.url, data=form).get("access_token")
        except RemoteError as exc:
            raise RemoteError(str(exc), exc.status, refused=True) from None  # the call itself never went out
        if not token:
            raise RemoteError(f"{self.name} gave no access token.", refused=True)
        return token

    def call(self, method: str, url: str, **kwargs: Any) -> dict:
        return self._send(method, url, **kwargs)

    def _send(self, method: str, url: str, **kwargs: Any) -> dict:
        try:
            r = self._http.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise RemoteError(f"{self.name} cannot be reached ({type(exc).__name__}).", refused=isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))) from None
        if r.status_code >= 300:
            raise RemoteError(f"{self.name} {_explained(r.status_code)} (HTTP {r.status_code}).", r.status_code, refused=r.status_code < 500 and r.status_code != 408)
        if not r.content:
            return {}
        try:
            body = r.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise RemoteError(f"{self.name} answered with something other than JSON.")
        return body
