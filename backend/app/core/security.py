import asyncio
import json
import time
from typing import Any

import httpx
import jwt
from fastapi import HTTPException, status
from jwt.algorithms import RSAAlgorithm

from app.core.config import settings


class ClerkJWTVerifier:
    """Verifies Clerk-issued RS256 JWTs using cached JWKS with key-rotation refresh."""

    def __init__(self, cache_ttl_seconds: int = 3600) -> None:
        self._cache_ttl = cache_ttl_seconds
        self._keys_by_kid: dict[str, dict[str, Any]] = {}
        self._parsed_keys: dict[str, Any] = {}
        self._last_fetched_at: float = 0.0
        self._last_forced_refresh_at: float = 0.0
        self._lock = asyncio.Lock()

    def _is_cache_valid(self) -> bool:
        return bool(self._keys_by_kid) and (time.monotonic() - self._last_fetched_at) < self._cache_ttl

    async def _fetch_jwks(self, force: bool = False) -> dict[str, dict[str, Any]]:
        if not force and self._is_cache_valid():
            return self._keys_by_kid

        async with self._lock:
            if not force and self._is_cache_valid():
                return self._keys_by_kid

            if not settings.CLERK_JWKS_URL:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="JWKS endpoint is not configured",
                    headers={"WWW-Authenticate": "Bearer"},
                )

            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.get(settings.CLERK_JWKS_URL)
                    response.raise_for_status()
                    jwks_data = response.json()
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Unable to fetch JWKS for token verification",
                    headers={"WWW-Authenticate": "Bearer"},
                ) from exc

            keys = jwks_data.get("keys", [])
            self._keys_by_kid = {k["kid"]: k for k in keys if "kid" in k}
            self._parsed_keys = {}
            now = time.monotonic()
            self._last_fetched_at = now
            if force:
                self._last_forced_refresh_at = now
            return self._keys_by_kid

    async def _get_signing_key(self, kid: str) -> Any:
        if self._is_cache_valid() and kid in self._parsed_keys:
            return self._parsed_keys[kid]

        keys = await self._fetch_jwks(force=False)
        jwk_dict = keys.get(kid)

        # Key rotation: refresh JWKS once if kid is not in cache (cooldown 60s against invalid-kid floods)
        if jwk_dict is None and (time.monotonic() - self._last_forced_refresh_at) >= 60.0:
            keys = await self._fetch_jwks(force=True)
            jwk_dict = keys.get(kid)

        if jwk_dict is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unknown token signing key",
                headers={"WWW-Authenticate": "Bearer"},
            )

        parsed = self._parsed_keys.get(kid)
        if parsed is None:
            parsed = RSAAlgorithm.from_jwk(json.dumps(jwk_dict))
            self._parsed_keys[kid] = parsed
        return parsed

    async def verify_token(self, token: str) -> dict[str, Any]:
        """Validate RS256 signature, exp, nbf, iss, and azp claims."""
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token header",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        if header.get("alg") != "RS256" or not header.get("kid"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unsupported token algorithm or missing key id",
                headers={"WWW-Authenticate": "Bearer"},
            )

        public_key = await self._get_signing_key(header["kid"])

        decode_options = {
            "require": ["exp", "sub"],
            "verify_signature": True,
            "verify_exp": True,
            "verify_nbf": True,
            "verify_iss": bool(settings.CLERK_ISSUER),
            "verify_aud": False,
        }

        try:
            payload: dict[str, Any] = jwt.decode(
                token,
                key=public_key,
                algorithms=["RS256"],
                issuer=settings.CLERK_ISSUER or None,
                leeway=60,
                options=decode_options,
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        authorized_parties = settings.authorized_parties_list
        if authorized_parties:
            azp = payload.get("azp")
            if not azp or azp not in authorized_parties:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Token authorized party (azp) is not allowed",
                    headers={"WWW-Authenticate": "Bearer"},
                )

        return payload


clerk_jwt_verifier = ClerkJWTVerifier()
