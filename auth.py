"""
Authentication and SQLite database persistence module.
Enforces bcrypt hashing, normalized usernames, minimum password lengths,
and parameterized SQL queries.
"""

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

import bcrypt

DB_DIR = "data"
DB_PATH = os.getenv("APP_DB_PATH", os.path.join(DB_DIR, "app.db"))
MIN_PASSWORD_LENGTH = 8
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300


def _resolve_db_path(db_path: Optional[str]) -> str:
    """Resolve explicit db_path or fall back to module-level DB_PATH at call time."""
    return DB_PATH if db_path is None else db_path


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create a database connection and ensure directory exists."""
    resolved = _resolve_db_path(db_path)
    db_dir = os.path.dirname(resolved)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize database tables with parameterized DDL."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                patient_name TEXT,
                age INTEGER,
                symptoms TEXT,
                top_prediction TEXT,
                confidence REAL,
                top3_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                username TEXT PRIMARY KEY,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until REAL DEFAULT NULL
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

    init_db(db_path)
    pwd_hash = hash_password(password)

    try:
        with get_connection(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (clean_user, pwd_hash),
            )
            conn.commit()
            return True, "Account created successfully! You can now log in."
    except sqlite3.IntegrityError:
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

    current_time = time.time() if now is None else now
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT locked_until FROM login_attempts WHERE username = ?",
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
    Authenticate user with SQLite-backed rate limiting.

    Returns:
        (user_dict_or_None, status_message)
    """
    clean_user = normalize_username(username)
    if not clean_user or not password:
        return None, "Invalid username or password."

    current_time = time.time() if now is None else now
    init_db(db_path)

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT failed_attempts, locked_until FROM login_attempts WHERE username = ?",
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
                "UPDATE login_attempts SET failed_attempts = 0, locked_until = NULL WHERE username = ?",
                (clean_user,),
            )
            conn.commit()
            failed_attempts = 0
        else:
            failed_attempts = int(attempt_row["failed_attempts"]) if attempt_row else 0

        cursor.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (clean_user,),
        )
        user_row = cursor.fetchone()
        if user_row and check_password(password, user_row["password_hash"]):
            cursor.execute(
                "DELETE FROM login_attempts WHERE username = ?",
                (clean_user,),
            )
            conn.commit()
            return {"id": user_row["id"], "username": user_row["username"]}, "Login successful!"

        new_attempts = failed_attempts + 1
        locked_until = (
            current_time + lockout_seconds if new_attempts >= max_attempts else None
        )
        cursor.execute(
            """
            INSERT INTO login_attempts (username, failed_attempts, locked_until)
            VALUES (?, ?, ?)
            ON CONFLICT(username) DO UPDATE SET
                failed_attempts = excluded.failed_attempts,
                locked_until = excluded.locked_until
            """,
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
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO assessments (
                user_id, patient_name, age, symptoms, top_prediction, confidence, top3_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                patient_name.strip() if patient_name else "Anonymous",
                int(age) if age is not None else 0,
                symptoms,
                top_prediction,
                float(confidence),
                top3_json,
            ),
        )
        conn.commit()
        return cursor.lastrowid # type: ignore


def get_user_assessments(
    user_id: int, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Retrieve all assessment records belonging strictly to user_id."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, patient_name, age, symptoms, top_prediction, confidence, top3_json, created_at
            FROM assessments
            WHERE user_id = ?
            ORDER BY id DESC
            """,
            (user_id,),
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

