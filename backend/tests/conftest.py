import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["ESG_DATA_DIR"] = tempfile.mkdtemp(prefix="esg_test_")
os.environ["ESG_MAX_RETRIES"] = "2"
os.environ.pop("ANTHROPIC_API_KEY", None)
SAMPLES = ROOT / "sample_data"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def wait_wf(client, wid, timeout=120):
    import time
    t0 = time.time()
    while time.time() - t0 < timeout:
        w = client.get(f"/api/workflows/{wid}").json()
        if w["status"] in ("completed", "failed"):
            return w
        time.sleep(0.3)
    raise TimeoutError(wid)


@pytest.fixture(scope="session")
def loaded(client):
    """Upload all sample docs + questionnaire A and run one complete workflow."""
    for f in sorted(SAMPLES.glob("Veridian*")):
        st = "secondary" if "Press" in f.name else "primary"
        r = client.post("/api/documents", files={"files": (f.name, f.read_bytes())}, data={"source_type": st})
        assert r.status_code == 200, r.text
    qa = client.post("/api/questionnaires", files={"file": ("Questionnaire_A_supplier.xlsx", (SAMPLES / "Questionnaire_A_supplier.xlsx").read_bytes())}).json()
    wid = client.post("/api/workflows", json={"objective": "Fill the supplier questionnaire and assess ESG compliance for FY2023-24", "questionnaire_ids": [qa["id"]], "period": "FY2023-24"}).json()["id"]
    wf = wait_wf(client, wid)
    return {"wid": wid, "qid": qa["id"], "wf": wf}
