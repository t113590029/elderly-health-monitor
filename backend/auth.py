import bcrypt
import secrets

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72

# ==================================================
# Password Hashing
# ==================================================

def hash_password(password):
    """將符合長度要求的密碼轉換為 bcrypt 雜湊值。"""

    if not isinstance(password, str):
        raise ValueError("Password must be a string.")

    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain at least {MIN_PASSWORD_LENGTH} characters."
        )

    password_bytes = password.encode("utf-8")

    if len(password_bytes) > MAX_PASSWORD_BYTES:
        raise ValueError(
            f"Password must not exceed {MAX_PASSWORD_BYTES} bytes."
        )

    return bcrypt.hashpw(
        password_bytes,
        bcrypt.gensalt(rounds=12)
    ).decode("utf-8")

def verify_password(password, password_hash):
    """驗證密碼是否正確。"""
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            password_hash.encode("utf-8")
        )
    except (ValueError, TypeError):
        return False
    
# ==================================================
# Login Timing Protection
# ==================================================

DUMMY_PASSWORD_HASH = hash_password(
    secrets.token_urlsafe(32)
)