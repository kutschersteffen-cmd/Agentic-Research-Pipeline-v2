"""Enterprise OIDC JWT / JWKS verification for StewardIQ (`ARP_AUTH_MODE=oidc`, Feature F33).

Verifies RS256 and ES256 bearer JWTs against an OIDC provider's JWKS endpoint using
``cryptography`` and ``httpx``, with thread-safe JWKS caching and live ``kid`` rotation
refresh. Enforces Architecture Rule R1 (reserved ``model`` subject forbidden, no role
escalation above ``viewer`` for unknown claims) and never echoes raw tokens in errors.
"""

from __future__ import annotations

import base64
import json
import threading
import time
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils
from fastapi import HTTPException

from arp.config import Settings
from arp.errors import NotConfigured

_SUPPORTED_ALGS = frozenset({"RS256", "ES256"})
_VALID_ROLES = frozenset({"viewer", "analyst", "approver"})
_VALID_GRANTS = frozenset({"snapshot_reader", "holdings_reader"})
_JWKS_CACHE_TTL_S = 300.0
_CLOCK_SKEW_S = 30

_jwks_lock = threading.Lock()
_jwks_cache: dict[str, tuple[float, dict[str, dict[str, Any]]]] = {}


def clear_jwks_cache() -> None:
    """Clear cached JWKS keysets (primarily for tests)."""
    with _jwks_lock:
        _jwks_cache.clear()


def validate_oidc_config(settings: Settings) -> None:
    """Fail fast at API startup when `ARP_AUTH_MODE=oidc` lacks required settings."""
    if settings.auth_mode != "oidc":
        return
    missing = [
        name
        for name, val in (
            ("ARP_OIDC_ISSUER", settings.oidc_issuer),
            ("ARP_OIDC_AUDIENCE", settings.oidc_audience),
            ("ARP_OIDC_JWKS_URI", settings.oidc_jwks_uri),
        )
        if not (val or "").strip()
    ]
    if missing:
        raise NotConfigured(
            f"ARP_AUTH_MODE=oidc requires {', '.join(missing)} to be configured."
        )


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode((segment + pad).encode("ascii"))
    except Exception as exc:
        raise HTTPException(401, "Malformed JWT encoding", headers={"WWW-Authenticate": "Bearer"}) from exc


def _b64url_to_int(segment: str) -> int:
    return int.from_bytes(_b64url_decode(segment), "big")


def _fetch_jwks(jwks_uri: str, *, force_refresh: bool = False) -> dict[str, dict[str, Any]]:
    now = time.monotonic()
    with _jwks_lock:
        cached = _jwks_cache.get(jwks_uri)
        if not force_refresh and cached is not None and (now - cached[0]) < _JWKS_CACHE_TTL_S:
            return cached[1]

    try:
        resp = httpx.get(jwks_uri, timeout=5.0)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        raise HTTPException(401, "Unable to fetch OIDC JWKS", headers={"WWW-Authenticate": "Bearer"}) from exc

    keys_list = payload.get("keys") if isinstance(payload, dict) else None
    if not isinstance(keys_list, list):
        raise HTTPException(401, "Invalid OIDC JWKS payload", headers={"WWW-Authenticate": "Bearer"})

    by_kid: dict[str, dict[str, Any]] = {}
    for idx, jwk in enumerate(keys_list):
        if isinstance(jwk, dict):
            kid = str(jwk.get("kid") or f"_idx_{idx}")
            by_kid[kid] = jwk

    with _jwks_lock:
        _jwks_cache[jwks_uri] = (now, by_kid)
    return by_kid


def _verify_signature(alg: str, jwk: dict[str, Any], signing_input: bytes, signature: bytes) -> None:
    try:
        if alg == "RS256":
            if jwk.get("kty") != "RSA":
                raise HTTPException(401, "JWKS key type mismatch", headers={"WWW-Authenticate": "Bearer"})
            pub_numbers = rsa.RSAPublicNumbers(
                e=_b64url_to_int(str(jwk["e"])),
                n=_b64url_to_int(str(jwk["n"])),
            )
            pub_key = pub_numbers.public_key()
            pub_key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
            return

        if alg == "ES256":
            if jwk.get("kty") != "EC":
                raise HTTPException(401, "JWKS key type mismatch", headers={"WWW-Authenticate": "Bearer"})
            pub_numbers = ec.EllipticCurvePublicNumbers(
                x=_b64url_to_int(str(jwk["x"])),
                y=_b64url_to_int(str(jwk["y"])),
                curve=ec.SECP256R1(),
            )
            pub_key = pub_numbers.public_key()
            if len(signature) == 64:
                r = int.from_bytes(signature[:32], "big")
                s = int.from_bytes(signature[32:], "big")
                der_sig = utils.encode_dss_signature(r, s)
            else:
                der_sig = signature
            pub_key.verify(der_sig, signing_input, ec.ECDSA(hashes.SHA256()))
            return
    except HTTPException:
        raise
    except (InvalidSignature, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(401, "Invalid JWT signature", headers={"WWW-Authenticate": "Bearer"}) from exc

    raise HTTPException(401, "Unsupported JWT algorithm", headers={"WWW-Authenticate": "Bearer"})


def _validate_jwt_claims(claims: dict[str, Any], settings: Settings) -> None:
    """Validate standard OIDC JWT claims: exp, nbf, iss, aud, sub."""
    now = time.time()
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or now > float(exp) + _CLOCK_SKEW_S:
        raise HTTPException(401, "JWT has expired", headers={"WWW-Authenticate": "Bearer"})

    nbf = claims.get("nbf")
    if nbf is not None and (not isinstance(nbf, (int, float)) or isinstance(nbf, bool) or now + _CLOCK_SKEW_S < float(nbf)):
        raise HTTPException(401, "JWT is not yet valid", headers={"WWW-Authenticate": "Bearer"})

    expected_iss = str(settings.oidc_issuer or "").rstrip("/")
    actual_iss = str(claims.get("iss") or "").rstrip("/")
    if not actual_iss or actual_iss != expected_iss:
        raise HTTPException(401, "Invalid JWT issuer", headers={"WWW-Authenticate": "Bearer"})

    expected_aud = str(settings.oidc_audience or "").strip()
    raw_aud = claims.get("aud")
    if isinstance(raw_aud, str):
        aud_ok = raw_aud == expected_aud
    elif isinstance(raw_aud, list):
        aud_ok = expected_aud in [str(a) for a in raw_aud]
    else:
        aud_ok = False
    if not aud_ok:
        raise HTTPException(401, "Invalid JWT audience", headers={"WWW-Authenticate": "Bearer"})

    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise HTTPException(401, "Missing JWT subject", headers={"WWW-Authenticate": "Bearer"})
    if sub.lower() == "model":
        raise HTTPException(403, "Reserved user_id 'model' is forbidden by Rule R1")


def verify_oidc_jwt(token: str, settings: Settings) -> dict[str, Any]:
    """Validate an OIDC JWT and return its verified claims (never leaking the raw token)."""
    validate_oidc_config(settings)
    parts = token.split(".")
    if len(parts) != 3 or not all(parts):
        raise HTTPException(401, "Malformed bearer JWT", headers={"WWW-Authenticate": "Bearer"})

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(401, "Invalid JWT JSON payload", headers={"WWW-Authenticate": "Bearer"}) from exc

    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise HTTPException(401, "Invalid JWT structure", headers={"WWW-Authenticate": "Bearer"})

    alg = str(header.get("alg") or "")
    if alg not in _SUPPORTED_ALGS:
        raise HTTPException(401, "Rejected JWT signing algorithm", headers={"WWW-Authenticate": "Bearer"})

    jwks_uri = str(settings.oidc_jwks_uri)
    kid = header.get("kid")
    keys = _fetch_jwks(jwks_uri, force_refresh=False)
    jwk = keys.get(str(kid)) if kid is not None else (next(iter(keys.values()), None) if len(keys) == 1 else None)
    if jwk is None:
        # Support seamless live JWKS kid rotation without API restart
        keys = _fetch_jwks(jwks_uri, force_refresh=True)
        jwk = keys.get(str(kid)) if kid is not None else (next(iter(keys.values()), None) if len(keys) == 1 else None)
    if jwk is None:
        raise HTTPException(401, "Unknown JWT signing key", headers={"WWW-Authenticate": "Bearer"})

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = _b64url_decode(sig_b64)
    _verify_signature(alg, jwk, signing_input, signature)
    _validate_jwt_claims(claims, settings)
    return claims


def claims_to_principal_kwargs(claims: dict[str, Any]) -> dict[str, Any]:
    """Map verified OIDC claims to safe Principal fields (unknown roles never escalate above viewer)."""
    sub = str(claims.get("sub") or "").strip()
    name = str(claims.get("name") or claims.get("email") or sub).strip() or sub
    raw_role = str(claims.get("role") or "").strip().lower()
    # Unknown or missing role is strictly clamped to viewer with zero elevated grants
    role = raw_role if raw_role in _VALID_ROLES else "viewer"

    raw_roles = claims.get("roles")
    grants: list[str] = []
    if raw_role in _VALID_ROLES and isinstance(raw_roles, list):
        for r in raw_roles:
            s = str(r).strip()
            if s in _VALID_GRANTS and s not in grants:
                grants.append(s)
    return {"user_id": sub, "name": name, "role": role, "roles": grants}
