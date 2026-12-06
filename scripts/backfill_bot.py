"""One-off: send every past Cora bot lead (with a phone) and its chat history to Cora Hub.

Run with the bot's own venv from the bot folder:
  .venv/bin/python backfill_bot.py [--send]
Reads the bot database only (no writes). Without --send it just counts.
Uses the same idempotency keys as the bot, so nothing is ever doubled.
"""
import json
import sys

import httpx

sys.path.insert(0, ".")
from cora.config import get_settings  # noqa: E402
from cora.crm import build_payload, sign  # noqa: E402
from cora.store import Store  # noqa: E402

s = get_settings()
store = Store(s.db_path, s.enc_key)
url, secret = s.crm_webhook_url, s.crm_webhook_secret
send = "--send" in sys.argv

rows = store._q(
    "SELECT v.id FROM conv v JOIN contacts c ON c.id=v.contact_id "
    "WHERE v.route != 'other' AND COALESCE(c.phone_enc,'') != '' ORDER BY v.id"
)
outcomes = {r["conv_id"]: r["result"] for r in store._q("SELECT conv_id, result FROM outcomes ORDER BY id")}
total = len(rows)
print(f"conversations with a phone: {total}")
if not send:
    sys.exit(0)
if not url or not secret:
    sys.exit("CRM_WEBHOOK_URL / CRM_WEBHOOK_SECRET are not set in the bot .env")

ok = dup = fail = msgs = 0
with httpx.Client(timeout=20) as client:
    for r in rows:
        cv = store.conv(r["id"])
        ct = store.contact_by_conv(r["id"])
        if not cv or not ct:
            continue
        events = ["lead.handoff" if cv.get("status") == "handed_off" else "lead.reported"]
        if cv.get("claimed_ts"):
            events.append("lead.claimed")
        if cv.get("lead_status") in ("done", "rejected"):
            events.append(f"lead.{cv['lead_status']}")
        if cv["id"] in outcomes:
            events.append(f"lead.{outcomes[cv['id']]}")
        for ev in events:
            payload = build_payload(ev, cv, ct, s.public_base_url)
            body = json.dumps(payload, ensure_ascii=False, default=str).encode()
            res = client.post(url, content=body, headers={
                "Content-Type": "application/json", "X-Cora-Event": ev, "X-Cora-Signature": sign(secret, body),
            })
            if res.status_code != 200:
                fail += 1
                print(f"conv {cv['id']} {ev}: HTTP {res.status_code}")
            elif res.json().get("duplicate"):
                dup += 1
            else:
                ok += 1
        # chat history, line by line, with the same keys the live bot uses (never doubled)
        for m in store.transcript(cv["id"], limit=1000):
            ts = float(m["ts"] or 0)
            payload = {"event": "lead.message", "conversation_id": cv["id"],
                       "idempotency_key": f"cora-msg-{cv['id']}-{m['role']}-{int(ts * 1000)}",
                       "message": {"role": m["role"], "text": (m["text"] or "")[:2000], "ts": ts}}
            body = json.dumps(payload, ensure_ascii=False, default=str).encode()
            res = client.post(url, content=body, headers={
                "Content-Type": "application/json", "X-Cora-Event": "lead.message", "X-Cora-Signature": sign(secret, body),
            })
            if res.status_code == 200 and not res.json().get("duplicate"):
                msgs += 1
print(f"sent: {ok}, already there: {dup}, failed: {fail}, chat lines: {msgs}")
