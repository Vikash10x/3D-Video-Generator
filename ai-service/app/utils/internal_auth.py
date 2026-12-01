"""Internal service-to-service authentication dependency."""

import hmac
from typing import Optional

from fastapi import Header, HTTPException, status

from app.config import get_settings


def require_internal_service_auth(
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
) -> None:
    """
    Verify internal service token from X-Internal-Token header against API_SECRET.
    """
    settings = get_settings()
    secret = (settings.api_secret or "").strip()

    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Internal service authentication is not configured.",
        )

    if not x_internal_token or not hmac.compare_digest(x_internal_token, secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized internal service request.",
        )
