"""Security headers for the pages the API serves itself (`ARP_FRONTEND_DIST`, the corporate launcher), B3-03.

The nginx image sets the same four in `frontend/nginx.conf`; a test keeps the two policies equal. The bearer token sits in
`localStorage`, so a script injected into the page could read it, and the page must not be framed from elsewhere."""

from __future__ import annotations

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
    "img-src 'self' data: blob:; connect-src 'self'; worker-src 'self' blob:; frame-src 'self' blob:; "
    "object-src 'self' blob:; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
)
HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "SAMEORIGIN",
}


class SecuredStaticFiles(StaticFiles):
    """The built frontend with the headers on every file it serves. API answers and `/docs` never pass through here
    (they are routes, and the mount is last), so API routes set their own (a file's sandbox) and Swagger UI keeps its CDN script."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        if path.startswith("assets/"):  # the board's diagram frame has an opaque origin, so its scripts load cross-origin
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"  # the name of a file changes with its content
        return response
