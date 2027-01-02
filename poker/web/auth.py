import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Dict, Optional


DEFAULT_ADMIN_USERNAME = os.environ.get("POKER_ADMIN_USER", "admin")
DEFAULT_ADMIN_PASSWORD = os.environ.get("POKER_ADMIN_PASSWORD", "admin123")
SESSION_COOKIE_NAME = "poker_session"
SESSION_TTL_SECONDS = 86400  # 24 hours


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    if not password or len(password) < 3:
        raise ValueError("Password must be at least 3 characters")
    salt_bytes = salt if salt is not None else os.urandom(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"{salt_bytes.hex()}:{dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, dk_hex = stored_hash.split(":", 1)
        salt_bytes = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except (ValueError, AttributeError):
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return hmac.compare_digest(actual, expected)


@dataclass
class UserAccount:
    username: str
    password_hash: str
    is_admin: bool = False

    def to_public_dict(self) -> dict:
        return {
            "username": self.username,
            "is_admin": self.is_admin,
        }


class AuthManager(object):
    """Manages user accounts, password verification, and persistent 24h session tokens."""

    def __init__(
        self,
        users: Optional[Dict[str, UserAccount]] = None,
        sessions: Optional[Dict[str, dict]] = None,
    ):
        self.users: Dict[str, UserAccount] = dict(users) if users else {}
        self.sessions: Dict[str, dict] = {}
        now = time.time()
        if sessions:
            for tok, entry in sessions.items():
                if isinstance(entry, str):
                    self.sessions[tok] = {
                        "username": entry,
                        "expires_at": now + SESSION_TTL_SECONDS,
                    }
                elif isinstance(entry, dict):
                    uname = entry.get("username")
                    exp = float(entry.get("expires_at", 0))
                    if uname and exp > now and uname in self.users:
                        self.sessions[tok] = {"username": uname, "expires_at": exp}
        self.ensure_default_admin()

    def ensure_default_admin(self) -> UserAccount:
        if not any(u.is_admin for u in self.users.values()):
            admin = UserAccount(
                username=DEFAULT_ADMIN_USERNAME,
                password_hash=hash_password(DEFAULT_ADMIN_PASSWORD),
                is_admin=True,
            )
            self.users[admin.username] = admin
            return admin
        return next(u for u in self.users.values() if u.is_admin)

    def create_user(
        self, username: str, password: str, is_admin: bool = False
    ) -> UserAccount:
        clean = (username or "").strip()
        if not clean or len(clean) > 24:
            raise ValueError("Username must be 1 to 24 characters")
        if any(ch.isspace() for ch in clean):
            raise ValueError("Username cannot contain spaces")
        if clean in self.users:
            raise ValueError(f"User {clean!r} already exists")
        acct = UserAccount(
            username=clean,
            password_hash=hash_password(password),
            is_admin=bool(is_admin),
        )
        self.users[clean] = acct
        return acct

    def set_password(self, username: str, new_password: str) -> None:
        if username not in self.users:
            raise ValueError(f"Unknown user: {username!r}")
        self.users[username].password_hash = hash_password(new_password)

    def delete_user(self, username: str) -> None:
        if username not in self.users:
            raise ValueError(f"Unknown user: {username!r}")
        del self.users[username]
        # Revoke all active sessions for this user
        for tok in [
            t
            for t, entry in self.sessions.items()
            if (entry.get("username") if isinstance(entry, dict) else entry) == username
        ]:
            del self.sessions[tok]

    def authenticate(self, username: str, password: str) -> Optional[UserAccount]:
        acct = self.users.get((username or "").strip())
        if acct is None:
            return None
        if not verify_password(password or "", acct.password_hash):
            return None
        return acct

    def create_session(self, username: str, ttl: int = SESSION_TTL_SECONDS) -> str:
        token = secrets.token_urlsafe(32)
        self.sessions[token] = {
            "username": username,
            "expires_at": time.time() + max(60, int(ttl)),
        }
        return token

    def get_user_for_token(self, token: Optional[str]) -> Optional[UserAccount]:
        if not token:
            return None
        entry = self.sessions.get(token)
        if not entry:
            return None
        if isinstance(entry, dict):
            if entry.get("expires_at", 0) <= time.time():
                del self.sessions[token]
                return None
            username = entry.get("username")
        else:
            username = entry
        if not username:
            return None
        return self.users.get(username)

    def revoke_session(self, token: Optional[str]) -> None:
        if token and token in self.sessions:
            del self.sessions[token]

    def export_sessions(self) -> Dict[str, dict]:
        """Return all non-expired sessions for persistence across server restarts."""
        now = time.time()
        valid: Dict[str, dict] = {}
        for tok, entry in list(self.sessions.items()):
            if isinstance(entry, dict):
                if entry.get("expires_at", 0) > now and entry.get("username") in self.users:
                    valid[tok] = dict(entry)
                else:
                    del self.sessions[tok]
        return valid
