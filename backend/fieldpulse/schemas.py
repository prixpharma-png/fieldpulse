from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    username: str
    password: str
    device_id: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(ORM):
    id: int
    username: str
    full_name: str
    role: str
    team: str | None
    manager_id: int | None
    erp_sales_person: str | None
    erp_user: str | None
    territories: list[str]
    active: bool
    device_id: str | None


class UserCreate(BaseModel):
    username: str
    full_name: str
    password: str = Field(min_length=8)
    role: str = Field("rep", pattern="^(rep|manager|admin)$")
    team: str | None = None
    manager_id: int | None = None
    erp_sales_person: str | None = None
    erp_user: str | None = None
    territories: list[str] = []


class UserUpdate(BaseModel):
    full_name: str | None = None
    password: str | None = Field(None, min_length=8)
    role: str | None = Field(None, pattern="^(rep|manager|admin)$")
    team: str | None = None
    manager_id: int | None = None
    erp_sales_person: str | None = None
    erp_user: str | None = None
    territories: list[str] | None = None
    active: bool | None = None
    reset_device: bool = False


class CustomerOut(ORM):
    erp_id: str
    name: str
    customer_group: str | None
    territory: str | None
    price_list: str | None
    mobile: str | None
    active: bool
    lat: float | None
    lng: float | None


class ItemOut(ORM):
    item_code: str
    item_name: str
    item_group: str | None
    stock_uom: str | None
    active: bool


class PriceOut(ORM):
    erp_id: str
    item_code: str
    price_list: str
    rate: float
    uom: str | None
    valid_from: date | None
    valid_upto: date | None


class MastersOut(BaseModel):
    server_time: datetime
    customers: list[CustomerOut]
    items: list[ItemOut]
    prices: list[PriceOut]
    territories: list[str]


class AttendanceIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=64)
    kind: str = Field(pattern="^(in|out)$")
    taken_at: datetime
    lat: float | None = None
    lng: float | None = None
    accuracy_m: float | None = None
    mock_location: bool = False
    selfie_base64: str | None = None  # JPEG, compressed on the phone (~200 KB)


class AttendanceOut(ORM):
    client_id: str
    kind: str
    taken_at: datetime
    lat: float | None
    lng: float | None
    accuracy_m: float | None
    has_selfie: bool = False
    mock_location: bool
    received_at: datetime


class VisitIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=64)
    customer_id: str | None = None
    lead_client_id: str | None = None
    check_in_at: datetime
    check_in_lat: float | None = None
    check_in_lng: float | None = None
    check_out_at: datetime | None = None
    check_out_lat: float | None = None
    check_out_lng: float | None = None
    purpose: str | None = None
    discussion: str | None = None
    products_detailed: list[str] = []
    next_action: str | None = None


class VisitOut(VisitIn, ORM):
    received_at: datetime


class LeadIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=64)
    contact_person: str
    business_name: str | None = None
    mobile: str | None = None
    city: str | None = None
    province: str | None = None
    territory: str | None = None
    notes: str | None = None
    created_on_phone: datetime | None = None


class LeadOut(LeadIn, ORM):
    push_state: str
    erp_name: str | None
    erp_status: str | None
    last_error: str | None


class OrderLineIn(BaseModel):
    item_code: str
    qty: float = Field(gt=0)
    uom: str | None = None


class OrderIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=64)
    customer_id: str
    visit_client_id: str | None = None
    delivery_date: date | None = None
    notes: str | None = None
    created_on_phone: datetime | None = None
    lines: list[OrderLineIn] = Field(min_length=1)


class OrderLineOut(ORM):
    item_code: str
    qty: float
    uom: str | None


class OrderOut(ORM):
    client_id: str
    customer_id: str
    visit_client_id: str | None
    delivery_date: date | None
    notes: str | None
    push_state: str
    push_attempts: int
    erp_name: str | None
    erp_status: str | None
    erp_docstatus: int | None
    erp_grand_total: float | None
    last_error: str | None
    lines: list[OrderLineOut]


class SyncLogOut(ORM):
    id: int
    at: datetime
    direction: str
    doctype: str
    ref: str | None
    ok: bool
    message: str | None
