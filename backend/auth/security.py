import os
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request, Response
from pwdlib import PasswordHash

COOKIE_NAME = "medgraph_token"
JWT_ALGORITHM = "HS256"
ENCRYPTED_PREFIX = "enc:v1:"

_password_hasher = PasswordHash.recommended()
_dummy_hash_cache: str | None = None

_ALLOWED_TEXT_EXTENSIONS = {".txt", ".csv", ".md"}
_BINARY_SIGNATURES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be set and at least 32 characters long.")
    return secret


def _get_token_ttl_minutes() -> int:
    raw = os.getenv("JWT_EXPIRE_MINUTES", "1440").strip()
    try:
        minutes = int(raw)
        return max(5, min(minutes, 10080))
    except ValueError:
        return 1440


def _cookie_secure() -> bool:
    return os.getenv("COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes"}


def _get_fernet() -> Fernet:
    key = os.getenv("DATA_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("DATA_ENCRYPTION_KEY must be set in environment.")
    return Fernet(key.encode("utf-8"))


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(plain_password, password_hash)
    except Exception:
        return False


def verify_dummy_password(plain_password: str) -> None:
    global _dummy_hash_cache
    if _dummy_hash_cache is None:
        _dummy_hash_cache = _password_hasher.hash("medgraph-dummy-timing-check")
    verify_password(plain_password, _dummy_hash_cache)


def create_access_token(user_id: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=_get_token_ttl_minutes())
    payload = {
        "sub": user_id,
        "email": email,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    payload = jwt.decode(
        token,
        _get_jwt_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "exp", "iat"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    return payload


def extract_token_from_request(request: Request) -> str | None:
    cookie_token = request.cookies.get(COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return None


def set_auth_cookie(response: Response, token: str) -> None:
    max_age = _get_token_ttl_minutes() * 60
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        max_age=max_age,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )


def encrypt_text(value: str | None) -> str:
    if value is None or value == "":
        return ""
    if value.startswith(ENCRYPTED_PREFIX):
        return value
    token = _get_fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{ENCRYPTED_PREFIX}{token}"


def decrypt_text(value: str | None) -> str:
    if value is None or value == "":
        return ""
    if not value.startswith(ENCRYPTED_PREFIX):
        return value
    raw_token = value[len(ENCRYPTED_PREFIX):].encode("ascii")
    try:
        return _get_fernet().decrypt(raw_token).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Failed to decrypt stored field; check DATA_ENCRYPTION_KEY.") from exc


def _detect_binary_mime(content: bytes) -> str | None:
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_upload_bytes(
    filename: str,
    content: bytes,
    max_bytes: int = 10 * 1024 * 1024,
) -> str:
    if not content:
        raise ValueError("Uploaded file is empty.")
    if len(content) > max_bytes:
        raise ValueError(f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.")

    lower_name = (filename or "").strip().lower()
    ext = os.path.splitext(lower_name)[1]

    if ext in _BINARY_SIGNATURES:
        detected = _detect_binary_mime(content)
        expected = _BINARY_SIGNATURES[ext]
        if detected != expected:
            raise ValueError(f"File contents do not match declared extension {ext}.")
        return expected

    if ext in _ALLOWED_TEXT_EXTENSIONS:
        if b"\x00" in content[:4096]:
            raise ValueError("Binary content is not allowed in text/CSV uploads.")
        if content.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04", b"%PDF-")):
            raise ValueError("File signature does not match a plain text or CSV document.")
        try:
            content.decode("utf-8")
            if ext == ".csv":
                return "text/csv"
            if ext == ".md":
                return "text/markdown"
            return "text/plain"
        except UnicodeDecodeError as exc:
            raise ValueError("Text/CSV upload must be valid UTF-8.") from exc
        return "text/csv" if ext == ".csv" else "text/plain"

    raise ValueError("Unsupported file type. Allowed: PDF, PNG, JPEG, WebP, TXT, CSV.")