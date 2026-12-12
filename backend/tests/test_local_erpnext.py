"""End-to-end tests against a REAL local ERPNext copy (never live).

Run:  FP_IT_ERP_URL=http://localhost:8080 FP_IT_KEY=... FP_IT_SECRET=... FP_IT_COMPANY="Prix Pharma Test" \
      python -m pytest tests/test_local_erpnext.py -v
"""
import os
import uuid
from urllib.parse import urlparse

import httpx
import pytest

from fieldpulse import main, sync
from fieldpulse.erp import ERPClient
from fieldpulse.models import Order, User
from .conftest import login

URL = os.getenv("FP_IT_ERP_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set FP_IT_ERP_URL to a LOCAL ERPNext copy")
if URL:
    assert urlparse(URL).hostname in ("localhost", "127.0.0.1"), "integration tests run on a local copy only"


class LoseReplyOnce(httpx.HTTPTransport):
    """Sends the request for real, then pretends the reply was lost (like a network cut)."""
    def __init__(self):
        super().__init__()
        self.armed = False

    def handle_request(self, request):
        resp = super().handle_request(request)
        if self.armed and request.method == "POST":
            self.armed = False
            resp.read()
            raise httpx.ReadTimeout("simulated network cut after ERPNext saved", request=request)
        return resp


@pytest.fixture
def real(env, monkeypatch):
    c, _, Session = env
    from fieldpulse.config import settings
    monkeypatch.setattr(settings, "erp_company", os.environ["FP_IT_COMPANY"])
    transport = LoseReplyOnce()
    mk = lambda: ERPClient(base_url=URL, api_key=os.environ["FP_IT_KEY"], api_secret=os.environ["FP_IT_SECRET"],
                           host_header="", transport=transport)
    main.erp_factory = mk
    with Session() as db:
        u = db.query(User).filter_by(username="ali").one()
        u.territories, u.erp_sales_person = ["Lahore", "Faisalabad"], "Ali Raza"
        db.commit()
    ah = login(c, "admin", "adminpass", None)
    r = c.post("/admin/sync/pull?full=true", headers=ah).json()
    assert all(isinstance(v, int) for v in r.values()), r
    return c, mk, transport, Session


def so_count(mk, cid):
    return len(mk().list("Sales Order", ["name"], filters=[["po_no", "=", cid]]))


def test_pull_gives_rep_their_customers_items_prices(real):
    c, *_ = real
    m = c.get("/masters", headers=login(c)).json()
    m["customers"] = [x for x in m["customers"] if not x["erp_id"].startswith("CUST-")]  # drop unit-test fixture
    assert len(m["customers"]) == 9 and {x["territory"] for x in m["customers"]} == {"Lahore", "Faisalabad"}
    assert len(m["items"]) >= 15 and len(m["prices"]) >= 15


def test_order_sent_three_times_is_one_draft_sales_order(real):
    c, mk, _, _ = real
    h, cid = login(c), str(uuid.uuid4())
    body = {"client_id": cid, "customer_id": "Al-Noor Poultry Farm", "notes": "prototype test",
            "lines": [{"item_code": "YP-001", "qty": 10}, {"item_code": "YP-003", "qty": 4}]}
    for _ in range(3):
        assert c.post("/orders", headers=h, json=body).status_code == 200
    o = c.get(f"/orders/{cid}", headers=h).json()
    assert o["push_state"] == "sent", o
    assert so_count(mk, cid) == 1
    so = mk().get("Sales Order", o["erp_name"])
    assert so["docstatus"] == 0
    assert {i["item_code"]: i["rate"] for i in so["items"]} == {"YP-001": 1850, "YP-003": 3400}  # from price list
    assert so["grand_total"] == 10 * 1850 + 4 * 3400
    assert so["sales_team"][0]["sales_person"] == "Ali Raza"


def test_network_cut_after_save_makes_no_duplicate(real):
    c, mk, transport, Session = real
    h, cid = login(c), str(uuid.uuid4())
    transport.armed = True
    c.post("/orders", headers=h, json={"client_id": cid, "customer_id": "Chenab Layers Farm",
                                       "lines": [{"item_code": "YP-005", "qty": 2}]})
    assert c.get(f"/orders/{cid}", headers=h).json()["push_state"] == "pending"
    assert so_count(mk, cid) == 1  # ERPNext did save it
    with Session() as db:
        db.query(Order).update({Order.next_try_at: None}); db.commit()
        sync.push_pending(db, mk())
    o = c.get(f"/orders/{cid}", headers=h).json()
    assert o["push_state"] == "sent" and o["erp_name"]
    assert so_count(mk, cid) == 1


def test_lead_reaches_erpnext_once(real):
    c, mk, _, _ = real
    h, cid = login(c), str(uuid.uuid4())
    body = {"client_id": cid, "contact_person": "Dr Bilal", "business_name": "Bilal Pet Clinic",
            "mobile": "03009998887", "city": "Lahore", "province": "Punjab", "territory": "Lahore",
            "notes": "Wants dewormer samples"}
    for _ in range(3):
        c.post("/leads", headers=h, json=body)
    rows = mk().list("Lead", ["name", "utm_source", "territory"], filters=[["ff_client_id", "=", cid]])
    assert len(rows) == 1 and rows[0]["utm_source"] == "Field Visit"
    assert c.get("/leads", headers=h).json()[0]["push_state"] == "sent"


def test_status_comes_back(real):
    c, mk, _, Session = real
    h, cid = login(c), str(uuid.uuid4())
    c.post("/orders", headers=h, json={"client_id": cid, "customer_id": "Al-Noor Poultry Farm",
                                       "lines": [{"item_code": "YP-002", "qty": 1}]})
    with Session() as db:
        assert sync.refresh_order_status(db, mk()) >= 1
    o = c.get(f"/orders/{cid}", headers=h).json()
    assert o["erp_status"] == "Draft" and o["erp_grand_total"] == 1200


def test_balance(real):
    c, *_ = real
    r = c.get("/customers/Al-Noor Poultry Farm/balance", headers=login(c))
    assert r.status_code == 200 and r.json()["balance"] == 0
