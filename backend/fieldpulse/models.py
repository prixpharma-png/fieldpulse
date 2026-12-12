"""Database tables. Master data mirrors ERPNext; field work lives only here."""
from datetime import datetime, date, timezone

from sqlalchemy import (Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .db import Base


class UTC(TypeDecorator):
    """Timezone-aware datetimes stored as UTC on every database (SQLite drops the zone)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, v, dialect):
        if v is None:
            return v
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)

    def process_result_value(self, v, dialect):
        if v is not None and v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v


def now():
    return datetime.now(timezone.utc)


ROLES = ("rep", "manager", "admin")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(140))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="rep")
    team: Mapped[str | None] = mapped_column(String(40))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    erp_sales_person: Mapped[str | None] = mapped_column(String(140))
    erp_user: Mapped[str | None] = mapped_column(String(140))  # ERPNext user email, for lead_owner
    territories: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    device_id: Mapped[str | None] = mapped_column(String(120))  # bound on first login
    token_version: Mapped[int] = mapped_column(Integer, default=0)  # bump to log out everywhere
    created_at: Mapped[datetime] = mapped_column(UTC(), default=now)


# ---------- master data pulled from ERPNext ----------
class Customer(Base):
    __tablename__ = "customers"
    erp_id: Mapped[str] = mapped_column(String(140), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    customer_group: Mapped[str | None] = mapped_column(String(140))
    territory: Mapped[str | None] = mapped_column(String(140), index=True)
    price_list: Mapped[str | None] = mapped_column(String(140))
    mobile: Mapped[str | None] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    erp_modified: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(UTC(), default=now, onupdate=now)


class Item(Base):
    __tablename__ = "items"
    item_code: Mapped[str] = mapped_column(String(140), primary_key=True)
    item_name: Mapped[str] = mapped_column(String(200))
    item_group: Mapped[str | None] = mapped_column(String(140))
    stock_uom: Mapped[str | None] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    erp_modified: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(UTC(), default=now, onupdate=now)


class ItemPrice(Base):
    __tablename__ = "item_prices"
    erp_id: Mapped[str] = mapped_column(String(140), primary_key=True)
    item_code: Mapped[str] = mapped_column(String(140), index=True)
    price_list: Mapped[str] = mapped_column(String(140), index=True)
    rate: Mapped[float] = mapped_column(Float)
    uom: Mapped[str | None] = mapped_column(String(40))
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_upto: Mapped[date | None] = mapped_column(Date)
    erp_modified: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(UTC(), default=now, onupdate=now)


class Territory(Base):
    __tablename__ = "territories"
    name: Mapped[str] = mapped_column(String(140), primary_key=True)
    parent: Mapped[str | None] = mapped_column(String(140))
    is_group: Mapped[bool] = mapped_column(Boolean, default=False)


class SalesPerson(Base):
    __tablename__ = "sales_persons"
    name: Mapped[str] = mapped_column(String(140), primary_key=True)
    parent: Mapped[str | None] = mapped_column(String(140))
    is_group: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class SyncState(Base):
    __tablename__ = "sync_state"
    doctype: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_modified: Mapped[str | None] = mapped_column(String(40))
    last_run: Mapped[datetime | None] = mapped_column(UTC())


class SyncLog(Base):
    __tablename__ = "sync_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UTC(), default=now)
    direction: Mapped[str] = mapped_column(String(10))  # pull / push
    doctype: Mapped[str] = mapped_column(String(80))
    ref: Mapped[str | None] = mapped_column(String(140))
    ok: Mapped[bool] = mapped_column(Boolean)
    message: Mapped[str | None] = mapped_column(Text)


# ---------- field work (backend only) ----------
class Attendance(Base):
    __tablename__ = "attendance"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # in / out
    taken_at: Mapped[datetime] = mapped_column(UTC())  # time on the phone
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    selfie_path: Mapped[str | None] = mapped_column(String(300))
    mock_location: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(UTC(), default=now)


class Visit(Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    customer_id: Mapped[str | None] = mapped_column(String(140))
    lead_client_id: Mapped[str | None] = mapped_column(String(64))
    check_in_at: Mapped[datetime] = mapped_column(UTC())
    check_in_lat: Mapped[float | None] = mapped_column(Float)
    check_in_lng: Mapped[float | None] = mapped_column(Float)
    check_out_at: Mapped[datetime | None] = mapped_column(UTC())
    check_out_lat: Mapped[float | None] = mapped_column(Float)
    check_out_lng: Mapped[float | None] = mapped_column(Float)
    purpose: Mapped[str | None] = mapped_column(String(60))
    discussion: Mapped[str | None] = mapped_column(Text)
    products_detailed: Mapped[list] = mapped_column(JSON, default=list)
    next_action: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UTC(), default=now)


PUSH_STATES = ("pending", "sent", "failed")


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    contact_person: Mapped[str] = mapped_column(String(140))
    business_name: Mapped[str | None] = mapped_column(String(200))
    mobile: Mapped[str | None] = mapped_column(String(40))
    city: Mapped[str | None] = mapped_column(String(80))
    province: Mapped[str | None] = mapped_column(String(80))
    territory: Mapped[str | None] = mapped_column(String(140))
    notes: Mapped[str | None] = mapped_column(Text)
    created_on_phone: Mapped[datetime | None] = mapped_column(UTC())
    push_state: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    push_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime | None] = mapped_column(UTC())
    erp_name: Mapped[str | None] = mapped_column(String(140))
    erp_status: Mapped[str | None] = mapped_column(String(40))
    last_error: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UTC(), default=now)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    customer_id: Mapped[str] = mapped_column(String(140))
    visit_client_id: Mapped[str | None] = mapped_column(String(64))
    delivery_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    created_on_phone: Mapped[datetime | None] = mapped_column(UTC())
    push_state: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    push_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime | None] = mapped_column(UTC())
    erp_name: Mapped[str | None] = mapped_column(String(140))
    erp_status: Mapped[str | None] = mapped_column(String(60))
    erp_docstatus: Mapped[int | None] = mapped_column(Integer)
    erp_grand_total: Mapped[float | None] = mapped_column(Float)
    last_error: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UTC(), default=now)
    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", cascade="all, delete-orphan",
                                                    order_by="OrderLine.idx")


class OrderLine(Base):
    __tablename__ = "order_lines"
    __table_args__ = (UniqueConstraint("order_id", "idx"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    item_code: Mapped[str] = mapped_column(String(140))
    qty: Mapped[float] = mapped_column(Float)
    uom: Mapped[str | None] = mapped_column(String(40))
    order: Mapped[Order] = relationship(back_populates="lines")
