import base64
import csv
import io

import pytest

from paper_tray import demo


def file(name: str) -> dict:
    return {"name": name, "data": base64.b64encode((demo.FOLDER / name).read_bytes()).decode()}


def code(reply) -> str:
    return reply.json()["code"]


def by_number(client, number: str) -> int:
    return next(d["id"] for d in client.get("/api/documents").json() if d["number"] == number)


def desk(client):
    return client.app.state.desk


def body(detail: dict, **changes) -> dict:
    return {"kind": detail["row"]["kind"], **detail["fields"], "rows": detail["rows"], **changes}


def test_doors(web):
    nobody = web()
    assert nobody.get("/health").json() == "ok"
    assert nobody.get("/api/auth/me").json() is None
    for path in ("documents", "orders", "suppliers", "model", "export/papers.csv", "samples", "documents/1/pages/0", "documents/1/file"):
        assert nobody.get(f"/api/{path}").status_code == 401, path
    viewer = web("viewer")
    assert len(viewer.get("/api/documents").json()) == 10
    for method, path in (
        ("POST", "documents"),
        ("PUT", "documents/1"),
        ("POST", "documents/1/approve"),
        ("DELETE", "documents/1"),
        ("POST", "keys"),
        ("GET", "users"),
    ):
        assert viewer.request(method, f"/api/{path}", json={}).status_code == 403, path
    assert nobody.post("/api/documents", content=b"x", headers={"content-type": "text/plain"}).status_code == 415
    policy = nobody.get("/api/status").headers["content-security-policy"]
    assert "default-src 'self'" in policy


def test_a_sheet_from_the_letterbox_to_the_books(web):
    clerk = web("clerk")
    number = clerk.post("/api/documents", json=file("try-harju-invoice.jpg")).json()
    assert clerk.get(f"/api/documents/{number}").json()["row"]["state"] == "waiting"
    assert code(clerk.post(f"/api/documents/{number}/approve", json={})) == "document.notYet"
    assert code(clerk.post("/api/documents", json=file("try-harju-invoice.jpg"))) == "file.again"
    assert desk(clerk).round() and not desk(clerk).round()
    seen = clerk.get(f"/api/documents/{number}").json()
    assert seen["fields"] | {} == {
        "supplier": "Harju Fasteners AS", "number": "A40917", "date": "2026-12-18", "due": seen["fields"]["due"], "po": "PO-1044", "currency": "EUR", "net": 800.0, "tax": 120.0, "total": 920.0,
    }  # fmt: skip
    assert seen["worries"] == [] and seen["row"]["look"] == 0
    picture = clerk.get(f"/api/documents/{number}/pages/0")
    assert picture.headers["content-type"] == "image/webp"
    assert clerk.get(f"/api/documents/{number}/file").content == (demo.FOLDER / "try-harju-invoice.jpg").read_bytes()
    assert clerk.post(f"/api/documents/{number}/approve", json={}).status_code == 204
    assert code(clerk.post(f"/api/documents/{number}/approve", json={})) == "document.done"
    assert code(clerk.put(f"/api/documents/{number}", json=body(seen))) == "document.done"
    assert code(clerk.request("DELETE", f"/api/documents/{number}", json={})) == "document.done"
    order = next(o for o in clerk.get("/api/orders").json() if o["po"] == "PO-1044")
    assert order["state"] == "same"
    assert order["lines"][0] == {"text": "Pan head screw M4x12", "billed": 20000, "delivered": 20000}


def test_it_warns_like_a_careful_bookkeeper(web):
    clerk = web("clerk")
    number = by_number(clerk, "BL-7731")
    seen = clerk.get(f"/api/documents/{number}").json()
    # The box went from 38.50 to 42.00, and more tape was billed than came.
    assert {w["code"] for w in seen["worries"]} == {"price", "order"}
    said = clerk.put(f"/api/documents/{number}", json=body(seen, total=1, due="2020-01-01", number="BL-7602")).json()
    assert {w["code"] for w in said} == {"price", "order", "sums", "due", "twin"}
    assert code(clerk.post(f"/api/documents/{number}/approve", json={})) == "document.twin"
    rows = [{**seen["rows"][0], "amount": 5}]
    assert {"rows", "row"} <= {w["code"] for w in clerk.put(f"/api/documents/{number}", json=body(seen, rows=rows)).json()}


def test_what_is_missing_has_to_be_filled_in(web):
    clerk = web("clerk")
    number = by_number(clerk, "INV-88140")
    seen = clerk.get(f"/api/documents/{number}").json()
    for field in ("supplier", "number", "date", "total", "currency"):
        clerk.put(f"/api/documents/{number}", json=body(seen, **{field: None}))
        assert code(clerk.post(f"/api/documents/{number}/approve", json={})) == f"need.{field}"
    clerk.put(f"/api/documents/{number}", json=body(seen, kind="other"))
    assert code(clerk.post(f"/api/documents/{number}/approve", json={})) == "document.kind"
    assert clerk.put(f"/api/documents/{number}", json=body(seen, currency="euro")).status_code == 422


def test_it_learns_from_corrections_and_keeps_score(web):
    clerk = web("clerk")
    before = clerk.get("/api/model").json()["here"]
    number = by_number(clerk, "INV-88140")
    seen = clerk.get(f"/api/documents/{number}").json()
    # Somebody says that the order number is really the invoice number.
    clerk.put(f"/api/documents/{number}", json=body(seen, number="PO-1047", po=None))
    assert clerk.post(f"/api/documents/{number}/approve", json={}).status_code == 204
    after = clerk.get("/api/model").json()["here"]
    assert after["documents"] == before["documents"] + 1 and after["untouched"] == before["untouched"]
    assert after["fields"]["number"] == {"right": before["fields"]["number"]["right"], "all": before["fields"]["number"]["all"] + 1}
    kuusi = next(x for x in clerk.get("/api/suppliers").json() if x["name"] == "Kuusi Metals Oy")
    assert "number" in kuusi["hints"]
    # The same paper again: now it answers as it was taught.
    clerk.post(f"/api/documents/{number}/reopen", json={})
    clerk.post(f"/api/documents/{number}/again", json={})
    assert clerk.get(f"/api/documents/{number}").json()["fields"]["number"] == "PO-1047"
    clerk.request("DELETE", f"/api/suppliers/{kuusi['id']}/hints/number", json={})
    clerk.post(f"/api/documents/{number}/again", json={})
    assert clerk.get(f"/api/documents/{number}").json()["fields"]["number"] == "INV-88140"


def test_orders_show_what_does_not_fit(web):
    orders = {o["po"]: o["state"] for o in web("viewer").get("/api/orders").json()}
    assert orders == {"PO-1021": "same", "PO-1038": "same", "PO-1040": "different", "PO-1042": "noInvoice", "PO-1044": "noInvoice"}


def test_export(web):
    clerk = web("clerk")
    text = clerk.get("/api/export/papers.csv?start=2026-11-10&end=2026-11-30").content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert [r["number"] for r in rows] == ["BL-7602", "DN-4410", "INV-88012"]
    assert rows[0]["total"] == "20276.80"
    lines = list(csv.DictReader(io.StringIO(clerk.get("/api/export/rows.csv").content.decode("utf-8-sig"))))
    assert {"text": "Aluminium disc 240 mm", "price": "1.18"}.items() <= next(
        r for r in lines if r["number"] == "INV-88012" and r["price"] == "1.18"
    ).items()
    number = by_number(clerk, "INV-88140")
    clerk.put(f"/api/documents/{number}", json=body(clerk.get(f"/api/documents/{number}").json(), supplier="=HYPERLINK(1)"))
    clerk.post(f"/api/documents/{number}/approve", json={})
    assert "'=HYPERLINK(1)" in clerk.get("/api/export/papers.csv").text


@pytest.mark.parametrize(
    ("data", "expected"), [("!!", "file.broken"), ("", "file.broken"), (base64.b64encode(b"hello there").decode(), "file.type")]
)
def test_files_that_are_refused(web, data, expected):
    assert code(web("clerk").post("/api/documents", json={"name": "x.jpg", "data": data})) == expected


def test_an_unreadable_file_does_not_stop_the_desk(web):
    clerk = web("clerk")
    bad = clerk.post("/api/documents", json={"name": "x.pdf", "data": base64.b64encode(b"%PDF-1.4 broken").decode()}).json()
    good = clerk.post("/api/documents", json=file("try-kuusi-delivery-note.pdf")).json()
    assert desk(clerk).round() and desk(clerk).round()
    rows = {d["id"]: d for d in clerk.get("/api/documents").json()}
    assert (rows[bad]["state"], rows[bad]["problem"]) == ("failed", "file.broken")
    assert rows[good]["state"] == "check" and rows[good]["number"] == "DN-4533"
    assert clerk.request("DELETE", f"/api/documents/{bad}", json={}).status_code == 204
    assert clerk.get(f"/api/documents/{bad}").status_code == 404


def test_other_systems(web):
    clerk = web("clerk")
    made = clerk.post("/api/keys", json={"name": "Mail robot"}).json()
    robot = web()
    head = {"Authorization": f"Bearer {made['secret']}"}
    number = robot.post("/api/v1/documents", json=file("try-kuusi-delivery-note.pdf"), headers=head).json()["id"]
    desk(clerk).round()
    got = robot.get(f"/api/v1/documents/{number}", headers=head).json()
    assert (got["state"], got["number"], got["rows"][0]["quantity"]) == ("check", "DN-4533", 80)
    done = robot.get("/api/v1/documents", headers=head).json()
    assert [d["state"] for d in done] == ["done"] * 8
    assert len(robot.get(f"/api/v1/documents?after={done[3]['id']}", headers=head).json()) == 4
    clerk.post(f"/api/keys/{made['id']}/revoke", json={})
    assert robot.get("/api/v1/documents", headers=head).status_code == 401


def test_people(web):
    clerk = web("clerk")
    number = clerk.post("/api/users", json={"email": "New@demo.test", "name": "New", "role": "viewer", "password": "paper-demo"}).json()
    assert (
        code(clerk.post("/api/users", json={"email": "new@demo.test", "name": "New", "role": "viewer", "password": "paper-demo"}))
        == "user.taken"
    )
    fresh = web("new")
    assert (
        clerk.put(f"/api/users/{number}", json={"email": "new@demo.test", "name": "New", "role": "viewer", "active": False}).status_code
        == 200
    )
    assert fresh.get("/api/documents").status_code == 401
    assert code(clerk.post("/api/auth/password", json={"current": demo.PASSWORD, "next": "something-else"})) == "user.demo"
