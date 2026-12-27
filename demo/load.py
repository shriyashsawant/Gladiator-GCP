"""Sends every email in demo/emails/loaded to the running app, so the inbox has cases to show.

GCP=1 ./demo/demo.sh load      (start the app first with GCP=1 ./demo/demo.sh start)
"""

import os
from pathlib import Path

import httpx

api = httpx.Client(base_url=os.environ.get("DEMO_URL", "http://127.0.0.1:8000"), timeout=120)
login = {"username": "agent", "password": os.environ["AGENT_PASSWORD"]}
agent = {"Authorization": f"Bearer {api.post('/api/login', json=login).json()['access_token']}"}

for path in sorted(Path(__file__).with_name("emails").glob("loaded/*.eml")):
    files = {"file": (path.name, path.read_bytes())}
    case = api.post("/api/cases/eml", headers=agent, files=files).raise_for_status().json()
    if case["status"] == "RECEIVED":
        # Reads and masks the attachments. It then stops at classification (not built yet).
        api.post(f"/api/cases/{case['case_id']}/process", headers=agent)
    status = api.get(f"/api/cases/{case['case_id']}", headers=agent).json()["status"]
    print(f"{path.name:32} {status}")
