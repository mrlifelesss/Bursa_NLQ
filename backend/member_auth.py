"""Verify Cognito access tokens for member endpoints."""

import os
import re
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=4)
def _key_client(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=5)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Sign-in required",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_member(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
) -> None:
    if credentials is None or len(credentials.credentials) > 16_384:
        raise _unauthorized()

    pool_id = os.getenv("COGNITO_USER_POOL_ID", "")
    client_id = os.getenv("COGNITO_CLIENT_ID", "")
    if not re.fullmatch(r"[a-z0-9-]+_[A-Za-z0-9]+", pool_id) or not client_id:
        raise HTTPException(status_code=503, detail="Sign-in service unavailable")

    region = pool_id.split("_", 1)[0]
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"
    token = credentials.credentials
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
            raise _unauthorized()
        signing_key = _key_client(issuer).get_signing_key(kid)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=issuer,
            options={
                # Cognito access tokens identify the app client via `client_id`.
                "verify_aud": False,
                "require": ["exp", "iss", "sub", "client_id", "token_use"],
            },
        )
    except jwt.exceptions.PyJWKClientConnectionError:
        raise HTTPException(status_code=503, detail="Sign-in service unavailable") from None
    except jwt.exceptions.PyJWTError:
        raise _unauthorized() from None

    if claims["token_use"] != "access" or claims["client_id"] != client_id:
        raise _unauthorized()
