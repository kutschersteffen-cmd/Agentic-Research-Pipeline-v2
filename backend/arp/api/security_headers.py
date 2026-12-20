"""Security headers for the pages the API serves itself (`ARP_FRONTEND_DIST`, the corporate launcher), B3-03.

The nginx image sets the same four in `frontend/nginx.conf`; a test keeps the two policies equal. The bearer token sits in
`localStorage`, so a script injected into the page could read it, and the page must not be framed from elsewhere."""

from __future__ import annotations

from fastapi import FastAPI, Request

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


def add_security_headers(app: FastAPI) -> None:
    """Adds the headers to every answer that is not an API answer (API routes set their own, e.g. a file's sandbox) or API documentation page."""

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(("/api", "/docs", "/redoc")):  # Swagger UI loads its script from a CDN
            for name, value in HEADERS.items():
                response.headers.setdefault(name, value)
        return response
