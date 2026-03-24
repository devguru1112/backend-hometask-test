import sys
from pathlib import Path

# ensure project root is importable when running from scripts/
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from app.main import app
from pathlib import Path

client = TestClient(app)

def run():
    print("Running smoke tests...")
    # login
    r = client.post("/login", json={"userId": "smoke_user"})
    print("/login ->", r.status_code, r.text)
    token = None
    if r.status_code == 200:
        token = r.json().get("token")

    headers = {"Authorization": f"Bearer {token}"} if token else {}

    # earn
    r2 = client.post("/earn", headers=headers, json={"amount": 5.0, "reason": "smoke"})
    print("/earn ->", r2.status_code, r2.text)

    # balance
    r3 = client.get("/balance", headers=headers)
    print("/balance ->", r3.status_code, r3.text)

    # events
    r4 = client.get("/events", headers=headers)
    print("/events ->", r4.status_code, r4.text)

    # track
    r5 = client.get("/track?character=42")
    print("/track ->", r5.status_code, r5.text)

    print("Smoke tests finished")

if __name__ == '__main__':
    run()
