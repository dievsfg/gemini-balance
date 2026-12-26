import os
import tempfile

ADMIN_PASSWORD = "correct horse battery staple"
CLIENT = "sk-test-client-000000000000"
GKEY = "AIza" + "A" * 35
GKEY2 = "AIza" + "B" * 35

os.environ.update(
    DATABASE_TYPE="sqlite",
    SQLITE_DATABASE="test.db",
    API_KEYS=f'["{GKEY}","{GKEY2}"]',
    ALLOWED_TOKENS=f'["{CLIENT}"]',
    MASTER_KEY="test-master-key-0123456789-0123456789",
    CHECK_INTERVAL_HOURS="24",
)
os.chdir(tempfile.mkdtemp())
os.symlink("/app/app", "app")

from app.core.auth import hash_password  # noqa: E402

os.environ["ADMIN_PASSWORD_HASH"] = hash_password(ADMIN_PASSWORD)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core import auth  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def server():
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture
def client(server):
    server.cookies.clear()
    auth.login_throttle.failures.clear()
    return server


@pytest.fixture
def admin(client):
    r = client.post("/auth", data={"password": ADMIN_PASSWORD}, follow_redirects=False)
    assert r.headers["location"] == "/keys"
    return client
