import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("FP_DATABASE_URL", "sqlite://")
os.environ.setdefault("FP_MEDIA_DIR", "/tmp/fp-test-media")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from fieldpulse import main
from fieldpulse.db import Base, get_db
from fieldpulse.models import Customer, Item, User
from fieldpulse.security import hash_password
from .fake_erp import FakeERP


@pytest.fixture
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    erp = FakeERP()

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = _db
    main.session_factory = Session
    main.erp_factory = erp.client
    db = Session()
    db.add_all([
        User(username="admin", full_name="Admin", password_hash=hash_password("adminpass"), role="admin"),
        User(username="ali", full_name="Ali Rep", password_hash=hash_password("alipass123"), role="rep",
             team="Yellow", territories=["Lahore"], erp_sales_person="Ali Rep"),
        Customer(erp_id="CUST-0001", name="Al-Noor Poultry Farm", territory="Lahore", price_list="Standard Selling"),
        Customer(erp_id="CUST-0099", name="Karachi Vet", territory="Karachi"),
        Item(item_code="ITEM-001", item_name="Vitamin AD3E 1L", stock_uom="Nos"),
    ])
    db.commit()
    db.close()
    with TestClient(main.app) as c:
        yield c, erp, Session
    main.app.dependency_overrides.clear()


def login(c, user="ali", pw="alipass123", device="phone-1"):
    r = c.post("/auth/login", json={"username": user, "password": pw, "device_id": device})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
