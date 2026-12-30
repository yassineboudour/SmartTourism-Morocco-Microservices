"""Server-side opaque sessions; PostgreSQL (app_auth) is the authority for revocation."""
from datetime import datetime, timedelta, timezone
import hashlib
import os
import secrets
from threading import BoundedSemaphore
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

ACCESS_TTL = timedelta(minutes=15)
SESSION_TTL = timedelta(days=30)
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
HASH_SLOTS = BoundedSemaphore(2)
PROFILE = "id, display_name, email, created_at, updated_at, active"


class AuthFailure(Exception):
    def __init__(self, status: int):
        self.status = status


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


class Accounts:
    def __init__(self):
        self.dummy = PASSWORDS.hash(secrets.token_hex(32))
        self.pool = ConnectionPool(
            open=False,
            min_size=0,
            max_size=4,
            timeout=3,
            check=ConnectionPool.check_connection,
            kwargs={
                "row_factory": dict_row,
                "connect_timeout": 3,
                "options": "-c statement_timeout=5000",
                "host": os.getenv("PGHOST", "127.0.0.1"),
                "port": os.getenv("PGPORT", "5433"),
                "dbname": os.getenv("PGDATABASE", "smarttourism"),
                "user": os.getenv("PGUSER", "svc_auth"),
            },
        )

    def _password(self, callback, *args):
        if not HASH_SLOTS.acquire(timeout=3):
            raise AuthFailure(429)
        try:
            return callback(*args)
        finally:
            HASH_SLOTS.release()

    def register(self, name: str, email: str, password: str) -> dict:
        password_hash = self._password(PASSWORDS.hash, password)
        try:
            with self.pool.connection() as conn:
                return conn.execute(
                    f"""
                    INSERT INTO app_auth.app_users (id, display_name, email, password_hash)
                    VALUES (%s,%s,%s,%s) RETURNING {PROFILE}
                    """,
                    (uuid.uuid4(), name, email, password_hash),
                ).fetchone()
        except psycopg.errors.UniqueViolation:
            raise AuthFailure(409) from None

    def _issue(self, conn, user_id, session_id=None):
        now = datetime.now(timezone.utc)
        access, refresh = secrets.token_hex(32), secrets.token_hex(32)
        if session_id is None:
            session_id = uuid.uuid4()
            expires = now + SESSION_TTL
            conn.execute(
                """
                INSERT INTO app_auth.sessions (id, user_id, access_hash, access_expires_at, expires_at)
                VALUES (%s,%s,%s,%s,%s)
                """,
                (session_id, user_id, digest(access), now + ACCESS_TTL, expires),
            )
        else:
            conn.execute(
                """
                UPDATE app_auth.sessions
                SET access_hash=%s, access_expires_at=%s
                WHERE id=%s
                """,
                (digest(access), now + ACCESS_TTL, session_id),
            )
        conn.execute(
            """
            INSERT INTO app_auth.refresh_tokens (token_hash, session_id)
            VALUES (%s,%s)
            """,
            (digest(refresh), session_id),
        )
        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "expires_in": int(ACCESS_TTL.total_seconds()),
        }

    def login(self, email: str, password: str) -> dict:
        with self.pool.connection() as conn:
            user = conn.execute(
                "SELECT id, password_hash, active FROM app_auth.app_users WHERE email=%s", (email,)
            ).fetchone()
        hashed = user["password_hash"] if user else self.dummy
        try:
            self._password(PASSWORDS.verify, hashed, password)
        except VerificationError:
            raise AuthFailure(401) from None
        if not user or not user["active"]:
            raise AuthFailure(401)
        with self.pool.connection() as conn:
            with conn.transaction():
                return self._issue(conn, user["id"])

    def profile(self, token: str) -> dict:
        with self.pool.connection() as conn:
            user = conn.execute(
                f"""
                SELECT u.id, u.display_name, u.email, u.created_at, u.updated_at, u.active
                FROM app_auth.sessions s
                JOIN app_auth.app_users u ON u.id = s.user_id
                WHERE s.access_hash=%s AND s.revoked_at IS NULL AND u.active
                  AND s.expires_at > now() AND s.access_expires_at > now()
                """,
                (digest(token),),
            ).fetchone()
        if not user:
            raise AuthFailure(401)
        return user

    def refresh(self, token: str) -> dict:
        reused = False
        with self.pool.connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    SELECT r.token_hash, r.used_at, s.id AS session_id, s.user_id,
                           s.revoked_at, s.expires_at AS session_expires, u.active
                    FROM app_auth.refresh_tokens r
                    JOIN app_auth.sessions s ON s.id = r.session_id
                    JOIN app_auth.app_users u ON u.id = s.user_id
                    WHERE r.token_hash=%s FOR UPDATE OF r, s
                    """,
                    (digest(token),),
                ).fetchone()
                if not row:
                    raise AuthFailure(401)
                if row["used_at"] is not None:
                    conn.execute(
                        "UPDATE app_auth.sessions SET revoked_at=now() "
                        "WHERE id=%s AND revoked_at IS NULL",
                        (row["session_id"],),
                    )
                    reused = True
                else:
                    now = datetime.now(timezone.utc)
                    if (
                        not row["active"]
                        or row["revoked_at"] is not None
                        or row["session_expires"] <= now
                    ):
                        raise AuthFailure(401)
                    conn.execute(
                        "UPDATE app_auth.refresh_tokens SET used_at=now() WHERE token_hash=%s",
                        (row["token_hash"],),
                    )
                    return self._issue(conn, row["user_id"], row["session_id"])
        if reused:
            raise AuthFailure(401)

    def logout(self, token: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """
                UPDATE app_auth.sessions SET revoked_at=now()
                WHERE id = (SELECT session_id FROM app_auth.refresh_tokens WHERE token_hash=%s)
                """,
                (digest(token),),
            )

    def healthy(self) -> bool:
        try:
            with self.pool.connection(timeout=1) as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except psycopg.Error:
            return False
