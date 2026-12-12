"""Pull master data from ERPNext and push Leads / draft Sales Orders to it.

Idempotency for pushes:
  1. Phone makes a UUID (client_id) and the backend stores it with a UNIQUE index,
     so a repeated upload returns the same record instead of a new one.
  2. Before inserting into ERPNext we search ERPNext for that client_id
     (Sales Order: po_no; Lead: custom field ff_client_id). If it is there already
     (e.g. the last attempt succeeded but the reply was lost), we just record it.
  3. One push at a time per record (process lock + row lock on PostgreSQL).
"""
import threading
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .config import settings
from .erp import ERPClient, ERPError
from .models import (Customer, Item, ItemPrice, Lead, Order, SalesPerson, SyncLog, SyncState, Territory,
                     User)

_push_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc)


def _log(db: Session, direction: str, doctype: str, ref: str | None, ok: bool, msg: str | None = None):
    db.add(SyncLog(direction=direction, doctype=doctype, ref=ref, ok=ok, message=(msg or "")[:2000]))


def _d(v):
    return date.fromisoformat(v) if v else None


# ------------------------------------------------------------------ pull
PULLS = {
    "Customer": dict(model=Customer, key="erp_id",
                     fields=["name", "customer_name", "customer_group", "territory", "default_price_list",
                             "disabled", "mobile_no", "modified"],
                     map=lambda r: dict(erp_id=r["name"], name=r["customer_name"], customer_group=r.get("customer_group"),
                                        territory=r.get("territory"), price_list=r.get("default_price_list"),
                                        mobile=r.get("mobile_no"), active=not r.get("disabled"),
                                        erp_modified=r["modified"])),
    "Item": dict(model=Item, key="item_code",
                 fields=["name", "item_name", "item_group", "stock_uom", "disabled", "is_sales_item", "modified"],
                 map=lambda r: dict(item_code=r["name"], item_name=r["item_name"], item_group=r.get("item_group"),
                                    stock_uom=r.get("stock_uom"),
                                    active=bool(r.get("is_sales_item")) and not r.get("disabled"),
                                    erp_modified=r["modified"])),
    "Item Price": dict(model=ItemPrice, key="erp_id", extra_filters=[["selling", "=", 1]],
                       fields=["name", "item_code", "price_list", "price_list_rate", "uom", "valid_from",
                               "valid_upto", "modified"],
                       map=lambda r: dict(erp_id=r["name"], item_code=r["item_code"], price_list=r["price_list"],
                                          rate=r["price_list_rate"], uom=r.get("uom"), valid_from=_d(r.get("valid_from")),
                                          valid_upto=_d(r.get("valid_upto")), erp_modified=r["modified"])),
    "Territory": dict(model=Territory, key="name", fields=["name", "parent_territory", "is_group", "modified"],
                      map=lambda r: dict(name=r["name"], parent=r.get("parent_territory"), is_group=bool(r.get("is_group")))),
    "Sales Person": dict(model=SalesPerson, key="name",
                         fields=["name", "parent_sales_person", "is_group", "enabled", "modified"],
                         map=lambda r: dict(name=r["name"], parent=r.get("parent_sales_person"),
                                            is_group=bool(r.get("is_group")), enabled=bool(r.get("enabled")))),
}


def pull_doctype(db: Session, erp: ERPClient, doctype: str, full: bool = False) -> int:
    spec = PULLS[doctype]
    state = db.get(SyncState, doctype) or SyncState(doctype=doctype)
    filters = list(spec.get("extra_filters", []))
    since = None if full else state.last_modified
    if since:
        filters.append(["modified", ">=", since])  # >= then upsert: never misses same-second edits
    rows = erp.list(doctype, spec["fields"], filters=filters, order_by="modified asc")
    model, key = spec["model"], spec["key"]
    for r in rows:
        values = spec["map"](r)
        obj = db.get(model, values[key])
        if obj is None:
            db.add(model(**values))
        else:
            for k, v in values.items():
                setattr(obj, k, v)
    if rows:
        state.last_modified = max(r["modified"] for r in rows)
    # deletions
    del_filters = [["deleted_doctype", "=", doctype]]
    if since:
        del_filters.append(["creation", ">=", since])
    for d in erp.list("Deleted Document", ["deleted_name"], filters=del_filters):
        obj = db.get(model, d["deleted_name"])
        if obj is not None:
            db.delete(obj)
    state.last_run = _now()
    db.merge(state)
    _log(db, "pull", doctype, None, True, f"{len(rows)} rows")
    db.commit()
    return len(rows)


def pull_all(db: Session, erp: ERPClient, full: bool = False) -> dict:
    out = {}
    for dt in ("Territory", "Sales Person", "Customer", "Item", "Item Price"):
        try:
            out[dt] = pull_doctype(db, erp, dt, full=full)
        except ERPError as e:
            db.rollback()
            _log(db, "pull", dt, None, False, str(e))
            db.commit()
            out[dt] = f"error: {e}"
    return out


def customer_balance(erp: ERPClient, customer: str) -> float:
    """Option B from the plan: total of submitted, unpaid Sales Invoices.
    (Option A, get_balance_on, is not callable over the API in ERPNext v16.)"""
    filters = [["customer", "=", customer], ["docstatus", "=", 1], ["outstanding_amount", "!=", 0]]
    if settings.erp_company:
        filters.append(["company", "=", settings.erp_company])
    rows = erp.list("Sales Invoice", ["outstanding_amount"], filters=filters)
    return round(sum(float(r["outstanding_amount"]) for r in rows), 2)


# ------------------------------------------------------------------ push
def _backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** max(attempts - 1, 0), 3600))


def _fail(rec, err: ERPError):
    rec.push_attempts += 1
    rec.last_error = str(err)
    if err.retryable and rec.push_attempts < settings.push_max_attempts:
        rec.push_state = "pending"
        rec.next_try_at = _now() + _backoff(rec.push_attempts)
    else:
        rec.push_state = "failed"
        rec.next_try_at = None


def order_payload(order: Order, user: User, customer: Customer | None) -> dict:
    today = date.today()
    doc = {
        "doctype": "Sales Order",
        "customer": order.customer_id,
        "transaction_date": today.isoformat(),
        "delivery_date": (order.delivery_date or today + timedelta(days=3)).isoformat(),
        "order_type": "Sales",
        "po_no": order.client_id,  # idempotency key (prototype); later custom field ff_client_id
        "docstatus": 0,            # draft only: office checks and submits
        "items": [{"item_code": l.item_code, "qty": l.qty, **({"uom": l.uom} if l.uom else {})}
                  for l in order.lines],  # no rate: ERPNext takes it from the price list
    }
    if settings.erp_company:
        doc["company"] = settings.erp_company
    if customer and customer.price_list:
        doc["selling_price_list"] = customer.price_list
    if user.erp_sales_person:
        doc["sales_team"] = [{"sales_person": user.erp_sales_person, "allocated_percentage": 100}]
    note = f"FieldPulse order by {user.full_name}" + (f": {order.notes}" if order.notes else "")
    doc["remarks"] = note[:1000]
    return doc


def lead_payload(lead: Lead, user: User) -> dict:
    doc = {
        "doctype": "Lead",
        "first_name": lead.contact_person,
        "company_name": lead.business_name,
        "mobile_no": lead.mobile,
        "city": lead.city,
        "state": lead.province,
        "territory": lead.territory,
        "utm_source": settings.erp_lead_source,  # v16: Lead source is a UTM Source link
        settings.erp_lead_client_field: lead.client_id,
    }
    if user.erp_user:
        doc["lead_owner"] = user.erp_user
    if lead.notes:
        doc["notes"] = [{"note": lead.notes}]
    return {k: v for k, v in doc.items() if v not in (None, "")}


def push_order(db: Session, erp: ERPClient, order: Order) -> Order:
    with _push_lock:
        order = db.execute(select(Order).where(Order.id == order.id).with_for_update()).scalar_one()
        if order.erp_name:
            return order
        try:
            found = erp.list("Sales Order", ["name", "status", "docstatus", "grand_total"],
                             filters=[["po_no", "=", order.client_id]])
            if found:
                doc, how = found[0], "found existing"
            else:
                user = db.get(User, order.user_id)
                doc = erp.insert("Sales Order", order_payload(order, user, db.get(Customer, order.customer_id)))
                how = "created"
            order.erp_name, order.erp_status = doc["name"], doc.get("status")
            order.erp_docstatus, order.erp_grand_total = doc.get("docstatus"), doc.get("grand_total")
            order.push_state, order.last_error, order.next_try_at = "sent", None, None
            order.push_attempts += 1
            _log(db, "push", "Sales Order", order.client_id, True, f"{how} {doc['name']}")
        except ERPError as e:
            _fail(order, e)
            _log(db, "push", "Sales Order", order.client_id, False, str(e))
        db.commit()
        return order


def push_lead(db: Session, erp: ERPClient, lead: Lead) -> Lead:
    with _push_lock:
        lead = db.execute(select(Lead).where(Lead.id == lead.id).with_for_update()).scalar_one()
        if lead.erp_name:
            return lead
        f = settings.erp_lead_client_field
        try:
            found = erp.list("Lead", ["name", "status"], filters=[[f, "=", lead.client_id]])
            if found:
                doc, how = found[0], "found existing"
            else:
                doc = erp.insert("Lead", lead_payload(lead, db.get(User, lead.user_id)))
                how = "created"
            lead.erp_name, lead.erp_status = doc["name"], doc.get("status")
            lead.push_state, lead.last_error, lead.next_try_at = "sent", None, None
            lead.push_attempts += 1
            _log(db, "push", "Lead", lead.client_id, True, f"{how} {doc['name']}")
        except ERPError as e:
            _fail(lead, e)
            _log(db, "push", "Lead", lead.client_id, False, str(e))
        db.commit()
        return lead


def push_pending(db: Session, erp: ERPClient) -> dict:
    due = or_(Lead.next_try_at.is_(None), Lead.next_try_at <= _now())
    leads = db.scalars(select(Lead).where(Lead.push_state == "pending", due)).all()
    for l in leads:
        push_lead(db, erp, l)
    due = or_(Order.next_try_at.is_(None), Order.next_try_at <= _now())
    orders = db.scalars(select(Order).where(Order.push_state == "pending", due)).all()
    for o in orders:
        push_order(db, erp, o)
    return {"leads": len(leads), "orders": len(orders)}


def refresh_order_status(db: Session, erp: ERPClient) -> int:
    """Read status of sent orders back from ERPNext so the rep can see it."""
    orders = db.scalars(select(Order).where(Order.erp_name.is_not(None),
                                            or_(Order.erp_docstatus.is_(None), Order.erp_docstatus < 2,
                                                Order.erp_status.not_in(["Completed", "Cancelled", "Closed"])))).all()
    by_name = {o.erp_name: o for o in orders}
    names = list(by_name)
    for i in range(0, len(names), 100):
        rows = erp.list("Sales Order", ["name", "status", "docstatus", "grand_total"],
                        filters=[["name", "in", names[i:i + 100]]])
        for r in rows:
            o = by_name[r["name"]]
            o.erp_status, o.erp_docstatus, o.erp_grand_total = r["status"], r["docstatus"], r["grand_total"]
    db.commit()
    return len(names)
