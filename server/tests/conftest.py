import os
import shutil
from collections.abc import Generator
from pathlib import Path

import pytest

SERVER_ROOT = Path(__file__).parents[1]
TEST_STORAGE = SERVER_ROOT / "storage" / "pytest-runtime"
TEST_DB = TEST_STORAGE / "yenz-test.db"

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["STORAGE_DIR"] = str(TEST_STORAGE)
os.environ["REDIS_URL"] = "redis://127.0.0.1:6399/15"
os.environ["SECRET_KEY"] = "pytest-secret-key-with-at-least-32-characters"
os.environ["WORKSPACE_RATE_LIMIT_PER_MINUTE"] = "10000"
_PLACEHOLDER_KEY = "pytest-placeholder-key-no-live-calls"

from dotenv import load_dotenv  # noqa: E402

# Developer convenience: a repo .env key enables live-model integration tests
# locally. In key-less CI the placeholder lets the app boot (it refuses to
# start without any key by design) while has_live_model_key() keeps tests that
# actually call the model skipped.
load_dotenv(SERVER_ROOT.parent / ".env")
if not (os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")):
    os.environ["DEEPSEEK_API_KEY"] = _PLACEHOLDER_KEY


def has_live_model_key() -> bool:
    """True only when a real key (not the placeholder) is available."""
    key = os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    return bool(key) and key != _PLACEHOLDER_KEY

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app, rate_windows  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database() -> Generator[None, None, None]:
    if TEST_STORAGE.exists():
        shutil.rmtree(TEST_STORAGE)
    TEST_STORAGE.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    seed()
    yield
    engine.dispose()
    shutil.rmtree(TEST_STORAGE, ignore_errors=True)


@pytest.fixture(scope="session")
def client(database: None) -> Generator[TestClient, None, None]:
    rate_windows.clear()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        json={"email": "demo@yenz.ai", "password": "Yenz123!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
