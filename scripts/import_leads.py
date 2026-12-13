"""Import new leads from a TSV file into a running Cora Hub through its API.

TSV columns (header row required): phone, company, contact_name, region, note
Keep the data files in backend/data/imports/ (gitignored: the repo is public, phone numbers stay out of it).

  python3 scripts/import_leads.py FILE.tsv            # dry run: shows what would be created
  python3 scripts/import_leads.py FILE.tsv --send     # creates the leads

Env: CORA_API (default https://main-cora-project.onrender.com), CORA_LOGIN / CORA_PASSWORD
(default: SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD from .env). If 2FA is on, the Telegram code is asked for.
A lead whose phone (last 9 digits) already exists in the Hub is skipped, so re-running never doubles anything.
"""
import csv
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent


def env_file() -> dict:
    out = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def call(base: str, method: str, path: str, token: str | None = None, body=None):
    req = urllib.request.Request(base + "/api/v1" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "cora-import/1.0")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    send = "--send" in sys.argv
    env = {**env_file(), **os.environ}
    base = env.get("CORA_API", "https://main-cora-project.onrender.com").rstrip("/")
    login = env.get("CORA_LOGIN") or env.get("SUPERADMIN_EMAIL")
    password = env.get("CORA_PASSWORD") or env.get("SUPERADMIN_PASSWORD")

    with open(args[0], newline="", encoding="utf-8") as f:
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f, delimiter="\t")]
    print(f"{len(rows)} rows in {args[0]} -> {base}")

    st, res = call(base, "POST", "/auth/login", body={"login": login, "password": password})
    if st != 200:
        sys.exit(f"login failed: {st} {res}")
    if res.get("twofa"):
        code = input(f"Telegram code ({res['twofa'].get('hint', '')}): ").strip()
        st, res = call(base, "POST", "/auth/login/2fa", body={"challenge": res["twofa"]["challenge"], "code": code})
        if st != 200:
            sys.exit(f"2FA failed: {st} {res}")
    token = res["access_token"]

    created = skipped = failed = 0
    for r in rows:
        digits = re.sub(r"\D", "", r["phone"])
        st, found = call(base, "GET", f"/leads?q={digits[-9:]}&limit=5", token)
        if st == 200 and found["items"]:
            skipped += 1
            print(f"  skip (exists #{found['items'][0]['id']}): {r['phone']} {r['company']}")
            continue
        body = {"phone": r["phone"], "company": r["company"] or None, "contact_name": r["contact_name"] or None,
                "region": r["region"] or None, "note": r["note"] or None, "source": "manual"}
        if not send:
            print(f"  would create: {r['phone']} {r['company']}")
            continue
        st, out = call(base, "POST", "/leads", token, body)
        if st == 201:
            created += 1
            print(f"  + #{out['id']} {out['title']}")
        else:
            failed += 1
            print(f"  ! {st} {r['phone']}: {out}")
    print(f"created {created}, skipped {skipped}, failed {failed}" + ("" if send else " (dry run, add --send)"))


if __name__ == "__main__":
    main()
