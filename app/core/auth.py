from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWKClientError

from app.core.config import settings

security = HTTPBearer()


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    # Keys are cached for 300 s by default; re-fetched automatically on cache miss.
    return PyJWKClient(f"{settings.SUPABASE_URL}/auth/v1/jwks", cache_keys=True)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    """FastAPI dependency that validates a Supabase JWT signed with ECC P-256 (ES256)."""
    token = credentials.credentials

    try:
        signing_key = _jwks_client().get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256"],
            audience="authenticated",
        )
    except PyJWKClientError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo obtener la clave pública de Supabase.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id: str | None = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token sin identificador de usuario.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # clinic_id lives in app_metadata (server-side claim) with user_metadata as fallback.
    app_metadata: dict = payload.get("app_metadata", {})
    user_metadata: dict = payload.get("user_metadata", {})
    clinic_id: str | None = app_metadata.get("clinic_id") or user_metadata.get("clinic_id")

    return {
        "user_id": user_id,
        "clinic_id": clinic_id,
        "email": payload.get("email"),
        "role": payload.get("role"),
    }
