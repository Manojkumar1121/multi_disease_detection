"""
Unit tests for Section 3: SQLite authentication, bcrypt password hashing,
username normalization, password policy, and per-user assessment storage.
"""

import json

import pytest

from auth import (
    LOCKOUT_SECONDS,
    MAX_LOGIN_ATTEMPTS,
    authenticate_user,
    authenticate_user_with_status,
    check_password,
    get_user_assessments,
    hash_password,
    init_db,
    is_account_locked,
    normalize_username,
    register_user,
    save_assessment,
)


@pytest.fixture
def temp_db(tmp_path):
    """Provide an isolated temporary SQLite database for tests."""
    db_file = str(tmp_path / "test_app.db")
    init_db(db_file)
    return db_file


def test_username_normalization():
    assert normalize_username("  DoctorBob  ") == "doctorbob"
    assert normalize_username("Alice_MD") == "alice_md"
    assert normalize_username("   ") == ""


def test_password_hashing():
    pwd = "SecurePassword123!"
    hashed = hash_password(pwd)
    assert hashed != pwd
    assert check_password(pwd, hashed) is True
    assert check_password("WrongPassword!", hashed) is False


def test_password_length_enforcement(temp_db):
    # Passwords shorter than 8 chars must be rejected
    success, msg = register_user("clinician1", "short", db_path=temp_db)
    assert success is False
    assert "at least 8 characters" in msg

    # Passwords of length >= 8 must be accepted
    success_valid, msg_valid = register_user("clinician1", "validpass123", db_path=temp_db)
    assert success_valid is True
    assert "Account created" in msg_valid


def test_user_registration_and_duplicate_prevention(temp_db):
    success, _ = register_user("DrHouse", "Diagnostician99", db_path=temp_db)
    assert success is True

    # Case-insensitive duplicate check
    dup_success, dup_msg = register_user("  drhouse  ", "AnotherPassword99", db_path=temp_db)
    assert dup_success is False
    assert "already exists" in dup_msg


def test_authentication_round_trip(temp_db):
    register_user("NurseJackie", "HospitalPass1", db_path=temp_db)

    # Valid login
    user = authenticate_user("  nursejackie ", "HospitalPass1", db_path=temp_db)
    assert user is not None
    assert user["username"] == "nursejackie"
    assert isinstance(user["id"], int)

    # Invalid password
    assert authenticate_user("nursejackie", "WrongHospitalPass", db_path=temp_db) is None

    # Nonexistent user
    assert authenticate_user("nonexistent", "HospitalPass1", db_path=temp_db) is None


def test_per_user_assessment_isolation(temp_db):
    register_user("user_a", "PasswordUserA1", db_path=temp_db)
    register_user("user_b", "PasswordUserB1", db_path=temp_db)

    user_a = authenticate_user("user_a", "PasswordUserA1", db_path=temp_db)
    user_b = authenticate_user("user_b", "PasswordUserB1", db_path=temp_db)

    # Save assessment for User A
    save_assessment(
        user_id=user_a["id"],
        patient_name="Patient 01",
        age=45,
        symptoms="cough, fever",
        top_prediction="Flu",
        confidence=0.88,
        top3_json=json.dumps([{"disease": "Flu", "probability": 0.88}]),
        db_path=temp_db,
    )

    # Save assessment for User B
    save_assessment(
        user_id=user_b["id"],
        patient_name="Patient 02",
        age=60,
        symptoms="chest_pain, shortness_of_breath",
        top_prediction="Heart Attack",
        confidence=0.92,
        top3_json=json.dumps([{"disease": "Heart Attack", "probability": 0.92}]),
        db_path=temp_db,
    )

    records_a = get_user_assessments(user_a["id"], db_path=temp_db)
    records_b = get_user_assessments(user_b["id"], db_path=temp_db)

    assert len(records_a) == 1
    assert records_a[0]["patient_name"] == "Patient 01"
    assert records_a[0]["top_prediction"] == "Flu"

    assert len(records_b) == 1
    assert records_b[0]["patient_name"] == "Patient 02"
    assert records_b[0]["top_prediction"] == "Heart Attack"


def test_login_rate_limiting_and_lockout(temp_db):
    register_user("ratelimit_user", "ValidPass123!", db_path=temp_db)
    t0 = 1000.0

    # First MAX_LOGIN_ATTEMPTS - 1 failed attempts should not lock
    for i in range(MAX_LOGIN_ATTEMPTS - 1):
        user, msg = authenticate_user_with_status(
            "ratelimit_user", "WrongPass", db_path=temp_db, now=t0 + i
        )
        assert user is None
        assert msg == "Invalid username or password."
        locked, _ = is_account_locked("ratelimit_user", db_path=temp_db, now=t0 + i)
        assert locked is False

    # Final allowed failure triggers lockout
    user, msg = authenticate_user_with_status(
        "ratelimit_user", "WrongPass", db_path=temp_db, now=t0 + 10
    )
    assert user is None
    assert "locked" in msg.lower()

    locked, remaining = is_account_locked("ratelimit_user", db_path=temp_db, now=t0 + 11)
    assert locked is True
    assert remaining > 0

    # Correct password is still rejected during lockout
    user_during_lock, lock_msg = authenticate_user_with_status(
        "ratelimit_user", "ValidPass123!", db_path=temp_db, now=t0 + 12
    )
    assert user_during_lock is None
    assert "Too many failed login attempts" in lock_msg

    # After lockout expires, valid password succeeds and clears attempt counter
    user_after, ok_msg = authenticate_user_with_status(
        "ratelimit_user",
        "ValidPass123!",
        db_path=temp_db,
        now=t0 + 10 + LOCKOUT_SECONDS + 1,
    )
    assert user_after is not None
    assert user_after["username"] == "ratelimit_user"
    assert ok_msg == "Login successful!"
    locked_after, _ = is_account_locked(
        "ratelimit_user", db_path=temp_db, now=t0 + 10 + LOCKOUT_SECONDS + 2
    )
    assert locked_after is False


def test_postgres_backend_adapter_and_queries(monkeypatch, tmp_path):
    """Verify PostgreSQL routing, SQL adaptation, and CRUD paths using a fake psycopg connection."""
    import auth

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@postgres:5432/multi_disease")

    # Explicit local file path must still resolve to SQLite for isolated tests
    local_target, is_pg_local = auth._resolve_target(str(tmp_path / "local.db"))
    assert is_pg_local is False
    assert local_target.endswith("local.db")

    # None target must pick up DATABASE_URL -> PostgreSQL
    pg_target, is_pg_env = auth._resolve_target(None)
    assert is_pg_env is True
    assert pg_target.startswith("postgresql://")
    assert auth._adapt_sql("SELECT * FROM users WHERE username = ?", True) == "SELECT * FROM users WHERE username = %s"

    executed = []

    class _FakeCursor:
        def execute(self, sql, params=None):
            executed.append((sql.strip(), params))

        def fetchone(self):
            sql = executed[-1][0]
            if "RETURNING id" in sql:
                return {"id": 42}
            if "FROM users" in sql:
                return {"id": 7, "username": "pg_user", "password_hash": hash_password("PgPass123!")}
            return None

        def fetchall(self):
            return [{"id": 42, "patient_name": "P1", "top_prediction": "Flu"}]

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return _FakeCursor()

        def commit(self):
            pass

    monkeypatch.setattr(auth.psycopg, "connect", lambda target, row_factory=None: _FakeConn())

    ok, msg = register_user("pg_user", "PgPass123!")
    assert ok is True
    assert "Account created" in msg
    assert any("SERIAL PRIMARY KEY" in s for s, _ in executed)
    assert any("%s" in s for s, _ in executed)

    user, auth_msg = authenticate_user_with_status("pg_user", "PgPass123!")
    assert user is not None and user["id"] == 7
    assert auth_msg == "Login successful!"

    rec_id = save_assessment(7, "P1", 30, "cough", "Flu", 0.9, "[]")
    assert rec_id == 42
    assert any("RETURNING id" in s for s, _ in executed)

    rows = get_user_assessments(7)
    assert len(rows) == 1 and rows[0]["top_prediction"] == "Flu"

