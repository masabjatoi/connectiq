from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.auth import service
from app.modules.auth.deps import current_user
from app.modules.auth.models import User
from app.modules.auth.schemas import Credentials, LoginRequest, UserOut

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_cookie(response: Response, new: service.NewSession) -> None:
    s = get_settings()
    response.set_cookie(
        s.session_cookie_name,
        new.token,
        max_age=s.session_ttl_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        path="/",
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserOut)
def register(body: Credentials, response: Response, db: Session = Depends(get_session)) -> UserOut:
    new = service.register(db, body.email, body.password)
    _set_cookie(response, new)
    return UserOut(id=new.user.id, email=new.user.email)


@router.post("/login", response_model=UserOut)
def login(
    body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_session)
) -> UserOut:
    client_ip = request.client.host if request.client else "unknown"
    new = service.login(db, get_redis(), body.email, body.password, client_ip)
    _set_cookie(response, new)
    return UserOut(id=new.user.id, email=new.user.email)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_session)) -> Response:
    s = get_settings()
    service.logout(db, request.cookies.get(s.session_cookie_name))
    response.delete_cookie(s.session_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut(id=user.id, email=user.email)
