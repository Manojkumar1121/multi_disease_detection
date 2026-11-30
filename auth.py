"""
Authentication and database persistence module (PostgreSQL + SQLite fallback).
Supports multi-replica deployments via DATABASE_URL (PostgreSQL / psycopg) while
keeping SQLite for isolated local tests and single-instance development.
Enforces bcrypt hashing, normalized usernames, minimum password lengths,
SQLite/PostgreSQL login rate limiting, and parameterized queries.
"""

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

import bcrypt

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]

DB_DIR = "data"
DB_PATH = os.getenv("APP_DB_PATH", os.path.join(DB_DIR, "app.db"))
MIN_PASSWORD_LENGTH = 8
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300


def _resolve_target(db_path: Optional[str]) -> Tuple[str, bool]:
    """
    Resolve database connection target and whether to use PostgreSQL.

    Explicit local file paths (used by tests) always stay on SQLite even if
    DATABASE_URL is configured in the environment.
    """
    if db_path is not None:
        if db_path.startswith(("postgresql://", "postgres://")):
            return db_path, True
        return db_path, False

    env_url = os.getenv("DATABASE_URL", "").strip()
    if env_url.startswith(("postgresql://", "postgres://")):
        return env_url, True
    return DB_PATH, False


def _adapt_sql(sql: str, use_postgres: bool) -> str:
    """Convert SQLite '?' placeholders to PostgreSQL '%s' placeholders when needed."""
    return sql.replace("?", "%s") if use_postgres else sql


def get_connection(db_path: Optional[str] = None) -> Any:
    """Create a PostgreSQL or SQLite connection based on target/env configuration."""
    target, use_postgres = _resolve_target(db_path)
    if use_postgres:
        if psycopg is None:
            raise RuntimeError("psycopg is required when DATABASE_URL points to PostgreSQL.")
        return psycopg.connect(target, row_factory=dict_row)

    db_dir = os.path.dirname(target)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize users, assessments, and login_attempts tables for SQLite or PostgreSQL."""
    _, use_postgres = _resolve_target(db_path)
    pk_col = "SERIAL PRIMARY KEY" if use_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    ts_col = "TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP" if use_postgres else "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    float_col = "DOUBLE PRECISION" if use_postgres else "REAL"

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS users (
                id {pk_col},
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at {ts_col}
            )
        """)
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS assessments (
                id {pk_col},
                user_id INTEGER NOT NULL REFERENCES users (id),
                patient_name TEXT,
                age INTEGER,
                symptoms TEXT,
                top_prediction TEXT,
                confidence {float_col},
                top3_json TEXT,
                created_at {ts_col}
            )
        """)
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS login_attempts (
                username TEXT PRIMARY KEY,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until {float_col} DEFAULT NULL
            )
        """)
        conn.commit()


def normalize_username(username: str) -> str:
    """Normalize username by trimming whitespace and converting to lowercase."""
    return username.strip().lower() if username else ""


def hash_password(password: str) -> str:
    """Hash password using bcrypt with salt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def check_password(password: str, hashed: str) -> bool:
    """Verify password against bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def register_user(
    username: str, password: str, db_path: Optional[str] = None
) -> Tuple[bool, str]:
    """
    Register a new user:
    - Normalizes username (strip, lowercase).
    - Enforces password length >= 8.
    - Hashes password with bcrypt.
    - Stores using parameterized SQL.

    Returns:
        (success, message)
    """
    clean_user = normalize_username(username)
    if not clean_user:
        return False, "Username cannot be empty."

    if len(clean_user) < 3:
        return False, "Username must be at least 3 characters long."

    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return False, f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."

    _, use_postgres = _resolve_target(db_path)
    init_db(db_path)
    pwd_hash = hash_password(password)

    integrity_errors: Tuple[type[BaseException], ...] = (
        (sqlite3.IntegrityError, psycopg.IntegrityError)
        if psycopg is not None
        else (sqlite3.IntegrityError,)
    )

    try:
        with get_connection(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                _adapt_sql("INSERT INTO users (username, password_hash) VALUES (?, ?)", use_postgres),
                (clean_user, pwd_hash),
            )
            conn.commit()
            return True, "Account created successfully! You can now log in."
    except integrity_errors:
        return False, "Username already exists. Please choose a different username."
    except Exception as e:
        return False, f"Registration error: {e}"


def is_account_locked(
    username: str,
    db_path: Optional[str] = None,
    now: Optional[float] = None,
) -> Tuple[bool, int]:
    """Check if username is currently rate-limited. Returns (is_locked, remaining_seconds)."""
    clean_user = normalize_username(username)
    if not clean_user:
        return False, 0

    _, use_postgres = _resolve_target(db_path)
    current_time = time.time() if now is None else now
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            _adapt_sql("SELECT locked_until FROM login_attempts WHERE username = ?", use_postgres),
            (clean_user,),
        )
        row = cursor.fetchone()
        if row and row["locked_until"] is not None:
            remaining = int(row["locked_until"] - current_time)
            if remaining > 0:
                return True, remaining
    return False, 0


def authenticate_user_with_status(
    username: str,
    password: str,
    db_path: Optional[str] = None,
    now: Optional[float] = None,
    max_attempts: int = MAX_LOGIN_ATTEMPTS,
    lockout_seconds: int = LOCKOUT_SECONDS,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    Authenticate user with database-backed rate limiting (PostgreSQL or SQLite).

    Returns:
        (user_dict_or_None, status_message)
    """
    clean_user = normalize_username(username)
    if not clean_user or not password:
        return None, "Invalid username or password."

    _, use_postgres = _resolve_target(db_path)
    current_time = time.time() if now is None else now
    init_db(db_path)

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            _adapt_sql(
                "SELECT failed_attempts, locked_until FROM login_attempts WHERE username = ?",
                use_postgres,
            ),
            (clean_user,),
        )
        attempt_row = cursor.fetchone()

        if attempt_row and attempt_row["locked_until"] is not None:
            if attempt_row["locked_until"] > current_time:
                remaining = max(1, int(attempt_row["locked_until"] - current_time))
                return (
                    None,
                    f"Too many failed login attempts. Please try again in {remaining} seconds.",
                )
            # Lockout expired: reset attempt counter
            cursor.execute(
                _adapt_sql(
                    "UPDATE login_attempts SET failed_attempts = 0, locked_until = NULL WHERE username = ?",
                    use_postgres,
                ),
                (clean_user,),
            )
            conn.commit()
            failed_attempts = 0
        else:
            failed_attempts = int(attempt_row["failed_attempts"]) if attempt_row else 0

        cursor.execute(
            _adapt_sql("SELECT id, username, password_hash FROM users WHERE username = ?", use_postgres),
            (clean_user,),
        )
        user_row = cursor.fetchone()
        if user_row and check_password(password, user_row["password_hash"]):
            cursor.execute(
                _adapt_sql("DELETE FROM login_attempts WHERE username = ?", use_postgres),
                (clean_user,),
            )
            conn.commit()
            return {"id": user_row["id"], "username": user_row["username"]}, "Login successful!"

        new_attempts = failed_attempts + 1
        locked_until = (
            current_time + lockout_seconds if new_attempts >= max_attempts else None
        )
        cursor.execute(
            _adapt_sql(
                """
                INSERT INTO login_attempts (username, failed_attempts, locked_until)
                VALUES (?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET
                    failed_attempts = excluded.failed_attempts,
                    locked_until = excluded.locked_until
                """,
                use_postgres,
            ),
            (clean_user, new_attempts, locked_until),
        )
        conn.commit()

        if locked_until is not None:
            return (
                None,
                f"Too many failed login attempts. Account locked for {lockout_seconds} seconds.",
            )

    return None, "Invalid username or password."


def authenticate_user(
    username: str, password: str, db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Authenticate user by normalized username and bcrypt password check,
    enforcing rate limiting.

    Returns:
        User dict {"id": int, "username": str} or None.
    """
    user, _ = authenticate_user_with_status(username, password, db_path=db_path)
    return user


def save_assessment(
    user_id: int,
    patient_name: str,
    age: int,
    symptoms: str,
    top_prediction: str,
    confidence: float,
    top3_json: str,
    db_path: Optional[str] = None,
) -> int:
    """Save an assessment record for the authenticated user."""
    _, use_postgres = _resolve_target(db_path)
    init_db(db_path)
    params = (
        user_id,
        patient_name.strip() if patient_name else "Anonymous",
        int(age) if age is not None else 0,
        symptoms,
        top_prediction,
        float(confidence),
        top3_json,
    )
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        if use_postgres:
            cursor.execute(
                """
                INSERT INTO assessments (
                    user_id, patient_name, age, symptoms, top_prediction, confidence, top3_json
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                params,
            )
            row = cursor.fetchone()
            conn.commit()
            return int(row["id"])
        cursor.execute(
            """
            INSERT INTO assessments (
                user_id, patient_name, age, symptoms, top_prediction, confidence, top3_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            params,
        )
        conn.commit()
        return int(cursor.lastrowid)  # type: ignore[arg-type]


def get_user_assessments(
    user_id: int, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Retrieve all assessment records belonging strictly to user_id."""
    _, use_postgres = _resolve_target(db_path)
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            _adapt_sql(
                """
                SELECT id, patient_name, age, symptoms, top_prediction, confidence, top3_json, created_at
                FROM assessments
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                use_postgres,
            ),
            (user_id,),
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
