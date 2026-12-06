"""The audit journal: sections, the sensitive filter, search, object names and the summary."""


async def test_journal_filters_names_and_summary(client, admin):
    boss, h = admin
    r = await client.post("/leads", json={"title": "Sharq Market", "phone": "+992901112244"}, headers=h)
    assert r.status_code == 201, r.text
    await client.put("/settings/lockout_attempts", json={"value": 6}, headers=h)

    leads = (await client.get("/audit", params={"category": "leads"}, headers=h)).json()
    assert leads["total"] >= 1 and all(i["action"].startswith(("lead.", "stage.", "pipeline.")) for i in leads["items"])
    row = next(i for i in leads["items"] if i["action"] == "lead.create")
    assert row["entity_name"] == "Sharq Market"

    risky = (await client.get("/audit", params={"sensitive": True}, headers=h)).json()
    assert any(i["action"] == "setting.update" for i in risky["items"])
    assert not any(i["action"] == "lead.create" for i in risky["items"])

    found = (await client.get("/audit", params={"q": "lockout"}, headers=h)).json()
    assert found["total"] >= 1
    assert (await client.get("/audit", params={"hide_logins": True}, headers=h)).json()["items"][0]["action"] != "auth.login"

    s = (await client.get("/audit/summary", headers=h)).json()
    assert s["total"] >= 3 and s["today"] >= 3 and s["people"] >= 1 and s["sensitive"] >= 1
    assert s["categories"]["leads"] >= 1 and s["categories"]["security"] >= 1
    assert s["days"][-1]["count"] >= 3 and s["top"][0]["actor_id"] == boss.id
