"""Upload the 100-document test pack (documents_uploads) into the running app - one calculation per set - and
compare the app's answers with expected_results.csv. Good for checking accuracy and filling Model health.

    python scripts/upload_test_pack.py C:\\TaxSync-AI\\documents_uploads --email you@gmail.com
    python scripts/upload_test_pack.py C:\\TaxSync-AI\\documents_uploads --email you@gmail.com --sets 1-5

Asks for the password (and the 6-digit code if 2-step login is on). Uses the real models, so the whole pack
takes about 10-15 minutes. "Documents ready" e-mails are switched off while it runs and switched back after.
The calculations are deleted automatically after 24 hours like any other."""
import argparse
import csv
import getpass
import sys
import time
from pathlib import Path

import requests

H = {"X-Requested-With": "TaxSync"}


def pick(sets, spec):
    if not spec:
        return sets
    a, _, b = spec.partition("-")
    lo, hi = int(a), int(b or a)
    return [s for s in sets if lo <= int(s.name.split("_")[1]) <= hi]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", help="the documents_uploads folder")
    ap.add_argument("--email", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:5000")
    ap.add_argument("--sets", help="e.g. 1-5 or 12 (default: all 40)")
    a = ap.parse_args()
    folder = Path(a.folder)
    expected = {r["set"]: r for r in csv.DictReader(open(folder / "expected_results.csv", encoding="utf-8-sig"))}
    sets = pick(sorted(p for p in folder.iterdir() if p.is_dir() and p.name.startswith("set_")), a.sets)

    s = requests.Session()
    s.headers.update(H)
    r = s.post(f"{a.url}/api/auth/login", json={"email": a.email, "password": getpass.getpass("Password (hidden): ")})
    if r.status_code != 200:
        sys.exit(f"login failed: {r.json().get('error')}")
    if r.json().get("two_factor"):
        r = s.post(f"{a.url}/api/auth/login/2fa", json={"ticket": r.json()["ticket"], "code": input("6-digit code: ").strip()})
        if r.status_code != 200:
            sys.exit(f"login failed: {r.json().get('error')}")
    emails = s.get(f"{a.url}/api/auth/me").json()["user"].get("emails", {})
    s.put(f"{a.url}/api/auth/me/emails", json={"notify_done": False})           # no 40 "ready" e-mails

    rows, ok = [], 0
    try:
        for n, d in enumerate(sets, 1):
            age = "60_to_80" if "senior" in d.name else "below_60"
            cid = s.post(f"{a.url}/api/cases", json={"user_inputs": {"age_band": age}}).json()["id"]
            files = sorted(f for f in d.iterdir() if f.name.startswith("upload_"))
            t0 = time.time()
            r = s.post(f"{a.url}/api/cases/{cid}/documents",
                       files=[("files", (f.name, f.read_bytes())) for f in files])
            if r.status_code not in (200, 202):
                print(f"{d.name}: upload refused - {r.json().get('error')}")
                continue
            job = r.json()["job"]
            while job and job["status"] in ("queued", "running"):
                time.sleep(2)
                job = s.get(f"{a.url}/api/jobs/{job['id']}").json()
            res = s.post(f"{a.url}/api/cases/{cid}/calculate").json()
            tax = res.get("tax") or {}
            e = expected.get(d.name, {})
            if not tax or tax.get("error"):
                print(f"[{n:2}/{len(sets)}] {d.name:<34} no result: {tax.get('error') if tax else res.get('error')}")
                rows.append({"set": d.name, "match": "no result"})
                continue
            got = (tax["recommended"], int(tax["old"]["total_tax"]), int(tax["new"]["total_tax"]))
            want = (e.get("expected_cheaper"), int(e.get("expected_old_tax", -1)), int(e.get("expected_new_tax", -1)))
            same = got == want
            ok += same
            print(f"[{n:2}/{len(sets)}] {d.name:<34} {len(files)} file(s) {time.time() - t0:5.1f}s  "
                  f"app: {got[0]} old {got[1]:>9,} new {got[2]:>9,}   {'OK' if same else 'DIFFERENT - expected ' + str(want)}")
            rows.append({"set": d.name, "files": len(files), "seconds": round(time.time() - t0, 1),
                         "app_cheaper": got[0], "app_old_tax": got[1], "app_new_tax": got[2],
                         "expected_cheaper": want[0], "expected_old_tax": want[1], "expected_new_tax": want[2],
                         "match": "yes" if same else "no", "case_id": cid})
    finally:
        if emails.get("notify_done", True):
            s.put(f"{a.url}/api/auth/me/emails", json={"notify_done": True})
    out = folder / "test_pack_results.csv"
    if rows:
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list({k: 1 for r in rows for k in r}))
            w.writeheader()
            w.writerows(rows)
    print(f"\n{ok} of {len(rows)} set(s) give exactly the expected result. Details: {out}")
    print("Values that differ: open that calculation in the app (History) and look at Check numbers.")


if __name__ == "__main__":
    main()
