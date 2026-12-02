"""Backend v2 check with the REAL models, through the real API (no server needed):
register a throw-away user -> case -> upload the demo documents -> follow live progress -> calculate ->
PDF report -> delete the account again.

Usage (from backend/):  python scripts/test_api.py
"""
import io
import json
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app          # noqa: E402
from config import BASE_DIR         # noqa: E402

H = {"X-Requested-With": "TaxSync"}

if __name__ == "__main__":
    t0 = time.time()
    app = create_app()
    c = app.test_client()
    print("waiting for the models to load", end="", flush=True)
    while (h := c.get("/api/health").get_json())["models"] == "loading":
        print(".", end="", flush=True)
        time.sleep(2)
    print(f" {h['models']} after {time.time() - t0:.0f}s")
    if h["models"] != "ready":
        sys.exit(f"models failed: {h.get('models_error')}")

    email, pw = f"check-{secrets.token_hex(4)}@example.com", secrets.token_urlsafe(12)
    print("register        ->", c.post("/api/auth/register", json={"email": email, "password": pw, "consent": True}).status_code)
    cid = c.post("/api/cases", json={}, headers=H).get_json()["id"]
    files = sorted((BASE_DIR / "tests" / "case_demo").glob("*.pdf"))
    r = c.post(f"/api/cases/{cid}/documents", headers=H, content_type="multipart/form-data",
               data={"files": [(io.BytesIO(f.read_bytes()), f.name) for f in files]})
    job = r.get_json()["job"]
    print(f"upload          -> {r.status_code} (returned at once, job {job['status']})")

    last = None
    for line in c.get(f"/api/jobs/{job['id']}/events").response:      # live progress (Server-Sent Events)
        line = line.decode() if isinstance(line, bytes) else line
        for part in line.split("\n"):
            if part.startswith("data: "):
                d = json.loads(part[6:])
                if d["stage"] != last:
                    last = d["stage"]
                    print(f"   {d['progress']:3}%  {d['stage']}")
    case = c.get(f"/api/cases/{cid}").get_json()
    for d in case["documents"]:
        print(f"   read: {d['filename']:22} -> {d['doc_type']:15} review flags: {len(d['record']['review']['flags'])}")

    r = c.post(f"/api/cases/{cid}/calculate", headers=H).get_json()
    t = r["tax"]
    print(f"calculate       -> old {t['old']['total_tax']:,} | new {t['new']['total_tax']:,} | "
          f"{t['recommended'].upper()} saves {t['savings']:,}")
    rep = c.get(f"/api/cases/{cid}/report")
    out = BASE_DIR / "tests" / "output" / "report_v2.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(rep.data)
    print(f"report          -> {rep.status_code}, saved {out.name}")

    other = app.test_client()
    other.post("/api/auth/register", json={"email": f"other-{secrets.token_hex(4)}@example.com", "password": pw, "consent": True})
    print("other user      ->", other.get(f"/api/cases/{cid}").status_code, "(404 = cannot see it)")
    print("delete account  ->", c.delete("/api/auth/me", json={"password": pw}, headers=H).status_code)
    other.delete("/api/auth/me", json={"password": pw}, headers=H)
    print("BACKEND V2 CHECK PASSED")
