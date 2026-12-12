import uuid

from fieldpulse import sync
from fieldpulse.models import Order
from .conftest import login

ORDER = lambda cid: {"client_id": cid, "customer_id": "CUST-0001",
                     "lines": [{"item_code": "ITEM-001", "qty": 10}]}


def test_login_roles_and_device_binding(env):
    c, _, _ = env
    assert c.post("/auth/login", json={"username": "ali", "password": "bad"}).status_code == 401
    h = login(c)
    assert c.get("/me", headers=h).json()["role"] == "rep"
    # rep cannot use admin endpoints
    assert c.post("/admin/sync/pull", headers=h).status_code == 403
    # second phone refused until admin resets device
    r = c.post("/auth/login", json={"username": "ali", "password": "alipass123", "device_id": "phone-2"})
    assert r.status_code == 403
    ah = login(c, "admin", "adminpass", None)
    uid = c.get("/me", headers=h).json()["id"]
    c.patch(f"/admin/users/{uid}", headers=ah, json={"reset_device": True})
    assert c.get("/me", headers=h).status_code == 401  # old token revoked
    login(c, device="phone-2")


def test_disabled_user_is_logged_out(env):
    c, _, _ = env
    h = login(c)
    ah = login(c, "admin", "adminpass", None)
    uid = c.get("/me", headers=h).json()["id"]
    c.patch(f"/admin/users/{uid}", headers=ah, json={"active": False})
    assert c.get("/me", headers=h).status_code == 401


def test_rep_sees_only_own_territory(env):
    c, _, _ = env
    m = c.get("/masters", headers=login(c)).json()
    assert [x["erp_id"] for x in m["customers"]] == ["CUST-0001"]


def test_same_order_sent_three_times_makes_one_sales_order(env):
    c, erp, Session = env
    h, cid = login(c), str(uuid.uuid4())
    results = [c.post("/orders", headers=h, json=ORDER(cid)).json() for _ in range(3)]
    assert len({r["client_id"] for r in results}) == 1
    assert len(erp.docs["Sales Order"]) == 1
    so = erp.docs["Sales Order"][0]
    assert so["po_no"] == cid and so["docstatus"] == 0 and "rate" not in so["items"][0]
    assert c.get(f"/orders/{cid}", headers=h).json()["erp_name"] == so["name"]
    # running the push job again does nothing
    with Session() as db:
        sync.push_pending(db, erp.client())
    assert len(erp.docs["Sales Order"]) == 1 and erp.inserts == 1


def test_network_cut_mid_upload_makes_no_duplicate(env):
    """ERPNext saved the order but the reply never arrived. Retry must find it, not insert again."""
    c, erp, Session = env
    h, cid = login(c), str(uuid.uuid4())
    erp.lose_reply_next_insert = True
    r = c.post("/orders", headers=h, json=ORDER(cid)).json()
    assert r["client_id"] == cid
    st = c.get(f"/orders/{cid}", headers=h).json()
    assert st["push_state"] == "pending" and "network" in st["last_error"]
    with Session() as db:
        db.query(Order).update({Order.next_try_at: None}); db.commit()
        sync.push_pending(db, erp.client())
    st = c.get(f"/orders/{cid}", headers=h).json()
    assert st["push_state"] == "sent" and st["erp_name"] == erp.docs["Sales Order"][0]["name"]
    assert len(erp.docs["Sales Order"]) == 1 and erp.inserts == 1


def test_erp_down_then_back(env):
    c, erp, Session = env
    h, cid = login(c), str(uuid.uuid4())
    erp.down = True
    c.post("/orders", headers=h, json=ORDER(cid))
    erp.down = False
    with Session() as db:
        db.query(Order).update({Order.next_try_at: None}); db.commit()
        sync.push_pending(db, erp.client())
    assert c.get(f"/orders/{cid}", headers=h).json()["push_state"] == "sent"
    assert len(erp.docs["Sales Order"]) == 1


def test_order_for_customer_outside_territory_rejected(env):
    c, erp, _ = env
    body = ORDER(str(uuid.uuid4())); body["customer_id"] = "CUST-0099"
    assert c.post("/orders", headers=login(c), json=body).status_code == 422
    assert erp.inserts == 0


def test_lead_pushed_once(env):
    c, erp, _ = env
    h, cid = login(c), str(uuid.uuid4())
    body = {"client_id": cid, "contact_person": "Dr Bilal", "business_name": "Bilal Pet Clinic",
            "mobile": "03001234567", "city": "Lahore", "notes": "Interested in dewormers"}
    for _ in range(3):
        c.post("/leads", headers=h, json=body)
    assert len(erp.docs["Lead"]) == 1
    lead = erp.docs["Lead"][0]
    assert lead["ff_client_id"] == cid and lead["utm_source"] == "Field Visit"
    assert c.get("/leads", headers=h).json()[0]["push_state"] == "sent"


def test_attendance_with_selfie_idempotent(env):
    import base64
    c, _, _ = env
    h, cid = login(c), str(uuid.uuid4())
    jpg = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 1000).decode()
    body = {"client_id": cid, "kind": "in", "taken_at": "2026-12-12T09:01:00+05:00", "lat": 31.52, "lng": 74.35,
            "accuracy_m": 12, "selfie_base64": jpg}
    a1 = c.post("/attendance", headers=h, json=body).json()
    a2 = c.post("/attendance", headers=h, json=body).json()
    assert a1["has_selfie"] and a1["received_at"] == a2["received_at"]
    assert len(c.get("/attendance", headers=h).json()) == 1
    body2 = dict(body, client_id=str(uuid.uuid4()), selfie_base64=base64.b64encode(b"PNG").decode())
    assert c.post("/attendance", headers=h, json=body2).status_code == 422


def test_visit_checkout_updates_same_visit(env):
    c, _, _ = env
    h, cid = login(c), str(uuid.uuid4())
    c.post("/visits", headers=h, json={"client_id": cid, "customer_id": "CUST-0001",
                                       "check_in_at": "2026-12-12T10:00:00+05:00", "check_in_lat": 31.5})
    c.post("/visits", headers=h, json={"client_id": cid, "check_in_at": "2026-12-12T10:00:00+05:00",
                                       "check_out_at": "2026-12-12T10:40:00+05:00", "discussion": "Detailed AD3E",
                                       "products_detailed": ["ITEM-001"]})
    v = c.get("/visits", headers=h).json()
    assert len(v) == 1 and v[0]["discussion"] == "Detailed AD3E" and v[0]["customer_id"] == "CUST-0001"
