"""Tests run fully offline: temp SQLite, hashing embeddings, offline engine, no network, no keys."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="coprof-test-")
os.environ.update({"DATA_DIR": _tmp, "EMBEDDED_WORKER": "false", "LLM_PROVIDER": "offline", "EMBED_PROVIDER": "hashing",
                   "VECTOR_STORE": "local", "RATE_LIMIT_PER_MIN": "100000", "LLM_RATE_LIMIT_PER_MIN": "100000"})
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import itertools  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import generate_synthetic_data as gen  # noqa: E402
from coprof.main import app  # noqa: E402

_n = itertools.count(1)


@pytest.fixture(scope="session")
def syn() -> Path:
    out = Path(_tmp) / "synthetic"
    gen.main(out)
    return out


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def make_user(client):
    email = f"prof{next(_n)}@test.edu"
    r = client.post("/api/auth/register", json={"email": email, "password": "password123", "name": "T"})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture
def auth(client):
    return make_user(client)


@pytest.fixture
def os_course(client, auth, syn):
    """A course with the synthetic OS textbook uploaded and indexed."""
    from coprof.jobs import drain

    c = client.post("/api/courses", headers=auth, json={"title": "Operating Systems", "student_level": "3rd year", "objectives": "OS basics",
                                                         "lecture_minutes": 50}).json()
    with open(syn / "os" / "textbook.pdf", "rb") as f:
        r = client.post(f"/api/courses/{c['id']}/materials", headers=auth, files={"file": ("textbook.pdf", f, "application/pdf")})
    assert r.status_code == 202, r.text
    drain()
    return c
