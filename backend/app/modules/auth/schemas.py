import uuid

from pydantic import BaseModel, Field


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=10, max_length=200)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ForgotPassword(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetPassword(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=10, max_length=200)


class VerifyEmail(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class DeleteAccount(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class SetupState(BaseModel):
    finished: bool


class AuthOptions(BaseModel):
    """What the sign-in page can offer here."""

    registration_open: bool
    email_ready: bool


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    email_verified: bool
    must_verify_email: bool  # nothing else works until the address is confirmed
    email_ready: bool  # this server can send email
    setup_finished: bool
