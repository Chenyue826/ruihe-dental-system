from test_workflows import env, key, write
from test_portal import patient


def test_reopen_done_ticket_requires_new_read_receipt(env):
    app, _, login, _ = env
    front = login("frontdesk")
    manager = login("manager")
    client, _ = patient(app, front)
    try:
        result = client.post("/api/portal/tickets", json={
            "clinic_id": 1, "kind": "FEEDBACK", "body": "复查材料是否齐全", "request_key": key()
        })
        assert result.status_code == 200
        tid = result.json()["id"]
        path = f"/patient-services/{tid}/reply"
        msgkey = f"service:{tid}"
        def msg():
            return next(v for v in client.get("/api/portal/messages").json() if v["key"] == msgkey)
        write(front, path, {"reply": "材料已备齐", "state": "DONE", "revision": 1})
        first = msg()
        assert first["version"] == "2" and not first["read"]
        assert client.post("/api/portal/messages/read", json={"key": msgkey, "version": "2"}).status_code == 200
        assert msg()["read"]
        write(manager, path, {"reply": "还需补一张影像", "state": "OPEN", "revision": 2})
        write(front, path, {"reply": "旧页的答复", "state": "DONE", "revision": 2}, 409)
        assert client.post("/api/portal/messages/read", json={"key": msgkey, "version": "2"}).status_code == 409
        current = msg()
        assert current["version"] == "3" and not current["read"]
        ticket = next(v for v in client.get("/api/portal/tickets").json() if v["id"] == tid)
        assert ticket["state"] == "OPEN"
        assert [(v["revision"], v["state"]) for v in ticket["replies"]] == [(2, "DONE"), (3, "OPEN")]
    finally:
        client.close()

