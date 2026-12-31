import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator

from backend.auth.dependencies import get_current_user
from backend.auth.security import (
    clear_auth_cookie,
    create_access_token,
    decrypt_text,
    hash_password,
    set_auth_cookie,
    verify_dummy_password,
    verify_password,
)
from backend.auth.store import (
    create_user,
    delete_user_and_data,
    export_user_records,
    get_user_auth_by_id,
    get_user_by_email,
    update_user_password,
    update_user_profile,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=100)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not EMAIL_RE.match(cleaned):
            raise ValueError("Please provide a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not EMAIL_RE.match(cleaned):
            raise ValueError("Please provide a valid email address.")
        return cleaned


class UpdateProfileRequest(BaseModel):
    full_name: str = Field(default="", max_length=100)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class UserPublic(BaseModel):
    id: str
    email: str
    full_name: str
    created_at: str


def _decrypt_export_value(value):
    if isinstance(value, str) and (value.startswith("enc:") or value.startswith("gAAAAA")):
        try:
            return decrypt_text(value)
        except RuntimeError:
            raise
        except Exception:
            return value
    return value


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response):
    user_id = uuid.uuid4().hex
    token = create_access_token(user_id=user_id, email=payload.email)
    pw_hash = hash_password(payload.password)
    try:
        user = create_user(
            email=payload.email,
            password_hash=pw_hash,
            full_name=payload.full_name,
            user_id=user_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    set_auth_cookie(response, token)
    return UserPublic(
        id=user["id"],
        email=user["email"],
        full_name=user["full_name"],
        created_at=user["created_at"],
    )


@router.post("/login", response_model=UserPublic)
def login(payload: LoginRequest, response: Response):
    user = get_user_by_email(payload.email)
    if user is None:
        verify_dummy_password(payload.password)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )

    if not user["is_active"] or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )

    token = create_access_token(user_id=user["id"], email=user["email"])
    set_auth_cookie(response, token)
    return UserPublic(
        id=user["id"],
        email=user["email"],
        full_name=user["full_name"],
        created_at=user["created_at"],
    )


@router.post("/logout")
def logout(response: Response):
    clear_auth_cookie(response)
    return {"status": "ok"}


@router.get("/me", response_model=UserPublic)
def read_me(current_user: dict = Depends(get_current_user)):
    return UserPublic(
        id=current_user["id"],
        email=current_user["email"],
        full_name=current_user["full_name"],
        created_at=current_user["created_at"],
    )


@router.patch("/me", response_model=UserPublic)
def update_me(
    payload: UpdateProfileRequest,
    current_user: dict = Depends(get_current_user),
):
    updated = update_user_profile(current_user["id"], payload.full_name)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    return UserPublic(
        id=updated["id"],
        email=updated["email"],
        full_name=updated["full_name"],
        created_at=updated["created_at"],
    )


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: dict = Depends(get_current_user),
):
    user = get_user_auth_by_id(current_user["id"])
    if user is None or not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    if not verify_password(payload.current_password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )
    new_hash = hash_password(payload.new_password)
    update_user_password(user["id"], new_hash)
    token = create_access_token(user_id=user["id"], email=user["email"])
    set_auth_cookie(response, token)
    return {"status": "ok"}


@router.get("/me/export")
def export_me(current_user: dict = Depends(get_current_user)):
    try:
        raw_data = export_user_records(current_user["id"])
        decrypted_data = {
            table: [
                {key: _decrypt_export_value(val) for key, val in row.items()}
                for row in rows
            ]
            for table, rows in raw_data.items()
        }
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": UserPublic(
            id=current_user["id"],
            email=current_user["email"],
            full_name=current_user["full_name"],
            created_at=current_user["created_at"],
        ).model_dump(),
        "data": decrypted_data,
    }


@router.delete("/me")
def delete_me(
    payload: DeleteAccountRequest,
    response: Response,
    current_user: dict = Depends(get_current_user),
):
    user = get_user_auth_by_id(current_user["id"])
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    if not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect password.",
        )
    deleted = delete_user_and_data(user["id"])
    clear_auth_cookie(response)
    return {"status": "ok", "deleted": deleted}