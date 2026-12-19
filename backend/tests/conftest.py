import pytest
import json


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite file."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("APPROVER_USERS", json.dumps({
        "reviewer": {"password": "reviewer-test-password", "role": "reviewer"},
        "manager": {"password": "manager-test-password", "role": "manager"},
        "employee": {"password": "employee-test-password", "role": "employee"}
    }))
