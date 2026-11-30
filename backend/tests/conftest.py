"""Test fixtures: isolated database, offline LLM mode, authenticated clients."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="wra-pytest-"))

os.environ["LLM_MODE"] = "mock"
os.environ["GEMINI_API_KEY"] = ""
os.environ["DATABASE_PATH"] = str(TEST_DATA_DIR / "app.db")
os.environ["JWT_SECRET_KEY"] = "pytest-only-secret-key-not-for-production"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as test_client:
        yield test_client


def _login(client, email: str, password: str) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture(scope="session")
def admin_token(client) -> str:
    return _login(client, "admin@halcom.local", "Admin123!")


@pytest.fixture(scope="session")
def technician_token(client) -> str:
    return _login(client, "tech@halcom.local", "Tech123!")


@pytest.fixture()
def admin_headers(admin_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture()
def technician_headers(technician_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {technician_token}"}
