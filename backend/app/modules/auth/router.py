from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import email
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.auth import deletion, links, service
from app.modules.auth.deps import must_verify, signed_in_user
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    AuthOptions,
    Credentials,
    DeleteAccount,
    ForgotPassword,
    LoginRequest,
    ResetPassword,
    SetupState,
    UserOut,
    VerifyEmail,
)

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


def _out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified_at is not None,
        must_verify_email=must_verify(user),
        email_ready=email.configured(),
        setup_finished=user.setup_finished_at is not None,
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/options", response_model=AuthOptions)
def options() -> AuthOptions:
    return AuthOptions(registration_open=get_settings().allow_registration, email_ready=email.configured())


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserOut)
def register(body: Credentials, response: Response, db: Session = Depends(get_session)) -> UserOut:
    new = service.register(db, body.email, body.password)
    if email.configured():
        links.request_verification(db, get_redis(), new.user)
    _set_cookie(response, new)
    return _out(new.user)


@router.post("/login", response_model=UserOut)
def login(
    body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_session)
) -> UserOut:
    new = service.login(db, get_redis(), body.email, body.password, _client_ip(request))
    _set_cookie(response, new)
    return _out(new.user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_session)) -> Response:
    s = get_settings()
    service.logout(db, request.cookies.get(s.session_cookie_name))
    response.delete_cookie(s.session_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(signed_in_user)) -> UserOut:
    return _out(user)


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
def forgot_password(body: ForgotPassword, request: Request, db: Session = Depends(get_session)) -> None:
    """Email a link to choose a new password. The answer is the same whether or not the account exists."""
    links.request_reset(db, get_redis(), body.email, _client_ip(request))


@router.post("/reset-password", response_model=UserOut)
def reset_password(body: ResetPassword, response: Response, db: Session = Depends(get_session)) -> UserOut:
    new = links.reset_password(db, body.token, body.password)
    _set_cookie(response, new)
    return _out(new.user)


@router.post("/send-verification", status_code=status.HTTP_204_NO_CONTENT)
def send_verification(user: User = Depends(signed_in_user), db: Session = Depends(get_session)) -> None:
    links.request_verification(db, get_redis(), user)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def verify_email(body: VerifyEmail, db: Session = Depends(get_session)) -> None:
    """Works signed out too: the link may be opened on another device."""
    links.verify_email(db, body.token)


@router.put("/setup", response_model=UserOut)
def setup(body: SetupState, user: User = Depends(signed_in_user)) -> UserOut:
    """Finish or skip the first-time setup, or bring it back."""
    user.setup_finished_at = datetime.now(UTC) if body.finished else None
    return _out(user)


@router.post("/delete-account", status_code=status.HTTP_202_ACCEPTED)
def delete_account(
    body: DeleteAccount,
    request: Request,
    response: Response,
    user: User = Depends(signed_in_user),
    db: Session = Depends(get_session),
) -> dict[str, str]:
    """Close the account now and delete everything it owns in the background."""
    deletion.request(db, get_redis(), user, body.password, _client_ip(request))
    response.delete_cookie(get_settings().session_cookie_name, path="/")
    return {"status": "deleting"}
