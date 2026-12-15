"""API integration tests: FastAPI TestClient on a throw-away SQLite database. Requires `pip install -r requirements-dev.txt`."""
import os
import tempfile
import time
from pathlib import Path

import pytest

TMP = tempfile.mkdtemp(prefix="onco-test-")
ADMIN_PW, DEMO_PW = "Admin-Passphrase-123", "Demo-Passphrase-123"
os.environ.update(ONCO_ENVIRONMENT="dev", ONCO_DATABASE_URL=os.environ.get("TEST_DATABASE_URL", f"sqlite:///{TMP}/test.db"), ONCO_SECRET_KEY="t" * 48, ONCO_STORAGE_DIR=f"{TMP}/storage", ONCO_JOB_BACKEND="inline",
                  ONCO_ADMIN_PASSWORD=ADMIN_PW, ONCO_DEMO_PASSWORD=DEMO_PW, ONCO_LOGIN_RATE_PER_MINUTE="1000", ONCO_SIGNUP_RATE_PER_HOUR="1000")

from fastapi.testclient import TestClient  # noqa: E402

from app.db import get_engine, session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.seed import bootstrap  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
SYN = REPO / "datasets" / "synthetic"
DEMO_JSON = REPO / "apps" / "web" / "public" / "demo-data"
API = "/api/v1"


@pytest.fixture(scope="session")
def client():
    Base.metadata.create_all(get_engine())
    with session_factory()() as db:
        bootstrap(db, demo=True)  # registers synthetic datasets, users, runs the 3 demo analyses synchronously
    with TestClient(app) as c:
        yield c


def login(client, email: str, pw: str = DEMO_PW) -> dict:
    r = client.post(f"{API}/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin@example.org", ADMIN_PW)


@pytest.fixture(scope="session")
def analyst(client):
    return login(client, "analyst@example.org")


@pytest.fixture(scope="session")
def reviewer(client):
    return login(client, "reviewer@example.org")


@pytest.fixture(scope="session")
def viewer(client):
    return login(client, "viewer@example.org")


def wait_run(client, headers, run_id: str, timeout: float = 60) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"{API}/analyses/{run_id}", headers=headers).json()
        if r["status"] in ("COMPLETED", "FAILED"):
            return r
        time.sleep(0.25)
    raise AssertionError("run did not finish in time")
