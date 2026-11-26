from collections.abc import Callable

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import decode_access_token
from app.services import DomainError


bearer = HTTPBearer(auto_error=False)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials:
        raise DomainError(401, "authentication_required", "Bearer access token is required.")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as exc:
        raise DomainError(401, "invalid_token", "Access token is invalid or expired.") from exc
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise DomainError(401, "invalid_token", "Access token user no longer exists.")
    return user


def roles_allowed(*roles: str) -> Callable:
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise DomainError(403, "permission_denied", "Your role cannot perform this action.")
        return user
    return dependency
