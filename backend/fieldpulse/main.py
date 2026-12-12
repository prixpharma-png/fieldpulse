"""FieldPulse backend API (FastAPI)."""
import base64
import binascii
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import sync
from .config import settings
from .db import Base, SessionLocal, engine, get_db
from .erp import ERPClient, ERPError
from .models import Attendance, Customer, Item, ItemPrice, Lead, Order, OrderLine, SyncLog, User, Visit
from .schemas import (AttendanceIn, AttendanceOut, CustomerOut, ItemOut, LeadIn, LeadOut, LoginIn, MastersOut,
                      OrderIn, OrderOut, PriceOut, RefreshIn, SyncLogOut, TokenOut, UserCreate, UserOut, UserUpdate,
                      VisitIn, VisitOut)
from .security import current_user, decode_token, hash_password, make_token, require_role, verify_password

@asynccontextmanager
async def lifespan(_app):
    if settings.jwt_secret == "change-me-in-production" and not settings.database_url.startswith("sqlite"):
        raise RuntimeError("Set FP_JWT_SECRET to a long random value before running on PostgreSQL")
    Base.metadata.create_all(engine)
    os.makedirs(settings.media_dir, exist_ok=True)
    yield


app = FastAPI(title="FieldPulse API", version="0.1.0", lifespan=lifespan)


# Tests replace these two to use a fake ERPNext and an in-memory database.
def erp_factory() -> ERPClient:
    return ERPClient()


session_factory = SessionLocal


@app.get("/health")
def health():
    return {"ok": True, "time": datetime.now(timezone.utc)}


# ------------------------------------------------------------------ auth
def _tokens(user: User) -> TokenOut:
    return TokenOut(access_token=make_token(user, "access"), refresh_token=make_token(user, "refresh"),
                    user=UserOut.model_validate(user))


@app.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username.strip().lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong username or password")
    if not user.active:
        raise HTTPException(403, "Account disabled. Contact your manager.")
    if user.role == "rep" and body.device_id:
        if user.device_id is None:
            user.device_id = body.device_id  # bind to first phone
            db.commit()
        elif user.device_id != body.device_id:
            raise HTTPException(403, "This account is linked to another phone. Ask admin to reset the device.")
    return _tokens(user)


@app.post("/auth/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    return _tokens(decode_token(body.refresh_token, "refresh", db))


@app.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


# ------------------------------------------------------------------ admin: users
@app.post("/admin/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    data = body.model_dump()
    data["username"] = data["username"].strip().lower()
    data["password_hash"] = hash_password(data.pop("password"))
    user = User(**data)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Username already exists")
    return user


@app.get("/admin/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_role("admin", "manager"))):
    return db.scalars(select(User).order_by(User.username)).all()


@app.patch("/admin/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db),
                _: User = Depends(require_role("admin"))):
    user = db.get(User, user_id) or _404()
    data = body.model_dump(exclude_unset=True)
    if data.pop("reset_device", False):
        user.device_id = None
        user.token_version += 1
    if "password" in data:
        user.password_hash = hash_password(data.pop("password"))
        user.token_version += 1
    if data.get("active") is False:
        user.token_version += 1  # log out everywhere
    for k, v in data.items():
        setattr(user, k, v)
    db.commit()
    return user


def _404():
    raise HTTPException(404, "Not found")


# ------------------------------------------------------------------ master data for the phone
def _visible_customers(db: Session, user: User):
    q = select(Customer)
    if user.role == "rep":
        q = q.where(Customer.territory.in_(user.territories or []))
    return q


@app.get("/masters", response_model=MastersOut)
def masters(since: datetime | None = Query(None, description="Only rows changed after this time"),
            db: Session = Depends(get_db), user: User = Depends(current_user)):
    cq, iq, pq = _visible_customers(db, user), select(Item), select(ItemPrice)
    if since:
        cq = cq.where(Customer.updated_at > since)
        iq = iq.where(Item.updated_at > since)
        pq = pq.where(ItemPrice.updated_at > since)
    return MastersOut(server_time=datetime.now(timezone.utc),
                      customers=db.scalars(cq.order_by(Customer.name)).all(),
                      items=db.scalars(iq.order_by(Item.item_name)).all(),
                      prices=db.scalars(pq).all(),
                      territories=user.territories or [])


@app.get("/customers/{customer_id}/balance")
def balance(customer_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = db.scalar(_visible_customers(db, user).where(Customer.erp_id == customer_id)) or _404()
    erp = erp_factory()
    try:
        return {"customer": c.erp_id, "balance": sync.customer_balance(erp, c.erp_id)}
    except ERPError as e:
        raise HTTPException(502, f"ERPNext: {e}")
    finally:
        erp.close()


# ------------------------------------------------------------------ helpers for idempotent create
def _existing(db: Session, model, client_id: str, user: User):
    obj = db.scalar(select(model).where(model.client_id == client_id))
    if obj is not None and obj.user_id != user.id:
        raise HTTPException(409, "client_id already used by another user")
    return obj


def _insert_once(db: Session, obj, model, client_id: str, user: User):
    """Insert; if a parallel upload won the race, return the stored one."""
    db.add(obj)
    try:
        db.commit()
        return obj, True
    except IntegrityError:
        db.rollback()
        return _existing(db, model, client_id, user), False


# ------------------------------------------------------------------ attendance
def _att_out(a: Attendance) -> AttendanceOut:
    out = AttendanceOut.model_validate(a)
    out.has_selfie = bool(a.selfie_path)
    return out


@app.post("/attendance", response_model=AttendanceOut)
def mark_attendance(body: AttendanceIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if (a := _existing(db, Attendance, body.client_id, user)) is not None:
        return _att_out(a)
    path = None
    if body.selfie_base64:
        try:
            raw = base64.b64decode(body.selfie_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "Selfie is not valid base64")
        if len(raw) > settings.max_selfie_bytes:
            raise HTTPException(413, "Selfie too large; compress on the phone")
        if not raw.startswith(b"\xff\xd8"):
            raise HTTPException(422, "Selfie must be a JPEG")
        day = body.taken_at.strftime("%Y/%m/%d")
        folder = os.path.join(settings.media_dir, "selfies", day)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{user.id}-{body.client_id}.jpg")
        with open(path, "wb") as f:
            f.write(raw)
    data = body.model_dump(exclude={"selfie_base64"})
    a, _ = _insert_once(db, Attendance(**data, user_id=user.id, selfie_path=path), Attendance, body.client_id, user)
    return _att_out(a)


@app.get("/attendance", response_model=list[AttendanceOut])
def my_attendance(day: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = select(Attendance).where(Attendance.user_id == user.id).order_by(Attendance.taken_at.desc()).limit(60)
    return [_att_out(a) for a in db.scalars(q).all()
            if day is None or a.taken_at.date().isoformat() == day]


# ------------------------------------------------------------------ visits
@app.post("/visits", response_model=VisitOut)
def save_visit(body: VisitIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Create, or update the same visit (e.g. check-out added later)."""
    v = _existing(db, Visit, body.client_id, user)
    if v is None:
        v, created = _insert_once(db, Visit(**body.model_dump(), user_id=user.id), Visit, body.client_id, user)
        if created:
            return v
    for k, val in body.model_dump(exclude={"client_id"}, exclude_unset=True).items():
        setattr(v, k, val)
    db.commit()
    return v


@app.get("/visits", response_model=list[VisitOut])
def my_visits(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return db.scalars(select(Visit).where(Visit.user_id == user.id).order_by(Visit.check_in_at.desc()).limit(100)).all()


# ------------------------------------------------------------------ leads & orders (pushed to ERPNext)
def _push_in_background(kind: str, record_id: int):
    db, erp = session_factory(), erp_factory()
    try:
        if kind == "lead":
            sync.push_lead(db, erp, db.get(Lead, record_id))
        else:
            sync.push_order(db, erp, db.get(Order, record_id))
    finally:
        erp.close()
        db.close()


@app.post("/leads", response_model=LeadOut)
def create_lead(body: LeadIn, bg: BackgroundTasks, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    if (l := _existing(db, Lead, body.client_id, user)) is not None:
        return l
    l, created = _insert_once(db, Lead(**body.model_dump(), user_id=user.id), Lead, body.client_id, user)
    if created:
        bg.add_task(_push_in_background, "lead", l.id)
    return l


@app.get("/leads", response_model=list[LeadOut])
def my_leads(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return db.scalars(select(Lead).where(Lead.user_id == user.id).order_by(Lead.id.desc()).limit(100)).all()


@app.post("/orders", response_model=OrderOut)
def create_order(body: OrderIn, bg: BackgroundTasks, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    if (o := _existing(db, Order, body.client_id, user)) is not None:
        return o
    if db.scalar(_visible_customers(db, user).where(Customer.erp_id == body.customer_id)) is None:
        raise HTTPException(422, "Unknown customer, or not in your territory")
    unknown = {l.item_code for l in body.lines} - set(
        db.scalars(select(Item.item_code).where(Item.item_code.in_([l.item_code for l in body.lines]))).all())
    if unknown:
        raise HTTPException(422, f"Unknown items: {', '.join(sorted(unknown))}")
    o = Order(**body.model_dump(exclude={"lines"}), user_id=user.id,
              lines=[OrderLine(idx=i, **l.model_dump()) for i, l in enumerate(body.lines, 1)])
    o, created = _insert_once(db, o, Order, body.client_id, user)
    if created:
        bg.add_task(_push_in_background, "order", o.id)
    return o


@app.get("/orders", response_model=list[OrderOut])
def my_orders(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(100)).all()


@app.get("/orders/{client_id}", response_model=OrderOut)
def get_order(client_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    o = db.scalar(select(Order).where(Order.client_id == client_id)) or _404()
    if o.user_id != user.id and user.role == "rep":
        _404()
    return o


# ------------------------------------------------------------------ admin: sync
@app.post("/admin/sync/pull")
def run_pull(full: bool = False, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    erp = erp_factory()
    try:
        return sync.pull_all(db, erp, full=full)
    finally:
        erp.close()


@app.post("/admin/sync/push")
def run_push(db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    erp = erp_factory()
    try:
        out = sync.push_pending(db, erp)
        out["status_refreshed"] = sync.refresh_order_status(db, erp)
        return out
    finally:
        erp.close()


@app.post("/admin/retry/{kind}/{client_id}")
def retry(kind: str, client_id: str, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    model = {"order": Order, "lead": Lead}.get(kind) or _404()
    rec = db.scalar(select(model).where(model.client_id == client_id)) or _404()
    if rec.erp_name:
        return {"state": rec.push_state, "erp_name": rec.erp_name}
    rec.push_state, rec.next_try_at, rec.push_attempts = "pending", None, 0
    db.commit()
    erp = erp_factory()
    try:
        rec = (sync.push_order if kind == "order" else sync.push_lead)(db, erp, rec)
    finally:
        erp.close()
    return {"state": rec.push_state, "erp_name": rec.erp_name, "error": rec.last_error}


@app.get("/admin/sync-log", response_model=list[SyncLogOut])
def sync_log(only_errors: bool = False, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    q = select(SyncLog).order_by(SyncLog.id.desc()).limit(200)
    if only_errors:
        q = q.where(SyncLog.ok.is_(False))
    return db.scalars(q).all()


@app.get("/admin/failed")
def failed(db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    return {
        "orders": [OrderOut.model_validate(o) for o in db.scalars(select(Order).where(Order.push_state == "failed"))],
        "leads": [LeadOut.model_validate(l) for l in db.scalars(select(Lead).where(Lead.push_state == "failed"))],
    }
