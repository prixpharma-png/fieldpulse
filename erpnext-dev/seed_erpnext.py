"""Load SAMPLE test data into a LOCAL ERPNext copy and create the integration user + API key.

NEVER run this against the live server. It refuses unless the URL is localhost/127.0.0.1
(or you pass --i-know-this-is-not-live).

    python seed_erpnext.py --url http://localhost:8080 --admin-password admin

Prints FP_ERP_API_KEY / FP_ERP_API_SECRET at the end for the backend .env file.
"""
import argparse
import json
import sys
from urllib.parse import urlparse

import httpx

COMPANY = "Prix Pharma Test"
ABBR = "PPT"
ROLE = "Field Force Integration"
API_USER = "fieldforce-api@example.com"

TERRITORIES = [  # (name, parent, is_group)
    ("Pakistan", "All Territories", 1),
    ("Punjab", "Pakistan", 1), ("Sindh", "Pakistan", 1),
    ("Lahore", "Punjab", 0), ("Faisalabad", "Punjab", 0), ("Multan", "Punjab", 0),
    ("Karachi", "Sindh", 0), ("Hyderabad", "Sindh", 0),
]
CUSTOMER_GROUPS = ["Veterinarian", "Poultry Farm", "Dairy Farm", "Pharmacy", "Distributor"]
SALES_PERSONS = [  # (name, parent, is_group)
    ("Yellow Team", "Sales Team", 1),
    ("Yellow NSM - Imran", "Yellow Team", 1),
    ("Yellow RSM Punjab - Kashif", "Yellow NSM - Imran", 1),
    ("Yellow RSM Sindh - Sajid", "Yellow NSM - Imran", 1),
    ("Ali Raza", "Yellow RSM Punjab - Kashif", 0),
    ("Usman Tariq", "Yellow RSM Punjab - Kashif", 0),
    ("Faheem Ahmed", "Yellow RSM Sindh - Sajid", 0),
]
ITEMS = [  # (code, name, rate PKR)
    ("YP-001", "Vitamin AD3E Oral 1L", 1850), ("YP-002", "Multivitamin + Electrolytes 1kg", 1200),
    ("YP-003", "Enrofloxacin 10% Oral 1L", 3400), ("YP-004", "Tylosin Tartrate WSP 100g", 950),
    ("YP-005", "Amprolium 20% WSP 500g", 1650), ("YP-006", "Doxycycline 50% WSP 100g", 1250),
    ("YP-007", "Liver Tonic Oral 1L", 1400), ("YP-008", "Toxin Binder 1kg", 900),
    ("YP-009", "Acidifier Liquid 1L", 1100), ("YP-010", "Calcium + Phosphorus Oral 1L", 1300),
    ("YP-011", "Coccidiostat Premix 1kg", 2100), ("YP-012", "Probiotic Powder 500g", 1550),
    ("YP-013", "Anti-stress Vitamin C 1kg", 800), ("YP-014", "Disinfectant Glutaraldehyde 1L", 2600),
    ("YP-015", "Ivermectin 1% Injection 50ml", 700),
]
CUSTOMERS = [  # (name, group, territory, mobile)
    ("Al-Noor Poultry Farm", "Poultry Farm", "Lahore", "03001110001"),
    ("Green Valley Broilers", "Poultry Farm", "Lahore", "03001110002"),
    ("Dr. Aslam Veterinary Clinic", "Veterinarian", "Lahore", "03001110003"),
    ("Shalimar Animal Pharmacy", "Pharmacy", "Lahore", "03001110004"),
    ("Lahore Vet Distributors", "Distributor", "Lahore", "03001110005"),
    ("Chenab Layers Farm", "Poultry Farm", "Faisalabad", "03001110006"),
    ("Lyallpur Poultry House", "Poultry Farm", "Faisalabad", "03001110007"),
    ("Dr. Saima Pet & Vet Care", "Veterinarian", "Faisalabad", "03001110008"),
    ("Faisal Agro Pharmacy", "Pharmacy", "Faisalabad", "03001110009"),
    ("Multan Hatchery", "Poultry Farm", "Multan", "03001110010"),
    ("Sultan Broiler Farm", "Poultry Farm", "Multan", "03001110011"),
    ("Dr. Javed Vet Hospital", "Veterinarian", "Multan", "03001110012"),
    ("Bahauddin Dairy Farm", "Dairy Farm", "Multan", "03001110013"),
    ("Karachi Poultry Traders", "Distributor", "Karachi", "03001110014"),
    ("Malir Broiler Farm", "Poultry Farm", "Karachi", "03001110015"),
    ("Dr. Rehana Vet Clinic", "Veterinarian", "Karachi", "03001110016"),
    ("Saddar Animal Medicos", "Pharmacy", "Karachi", "03001110017"),
    ("Indus Layers", "Poultry Farm", "Hyderabad", "03001110018"),
    ("Hyderabad Vet Store", "Pharmacy", "Hyderabad", "03001110019"),
    ("Latifabad Poultry Farm", "Poultry Farm", "Hyderabad", "03001110020"),
]
READ = ["Customer", "Address", "Contact", "Item", "Item Group", "Item Price", "Price List", "Territory",
        "Customer Group", "Sales Person", "Warehouse", "UOM", "Company", "Deleted Document",
        "Account",        # needed to create a Sales Order (debtors account check)
        "Sales Invoice"]  # outstanding balance (read only)
CREATE = ["Lead", "Sales Order"]


class Admin:
    def __init__(self, url, pw):
        self.s = httpx.Client(base_url=url, timeout=300)
        r = self.s.post("/api/method/login", json={"usr": "Administrator", "pwd": pw})
        r.raise_for_status()

    def call(self, method, path, **kw):
        r = self.s.request(method, path, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:400]}")
        return r.json()

    def exists(self, doctype, name):
        return self.s.get(f"/api/resource/{doctype}/{name}").status_code == 200

    def ensure(self, doctype, name, doc):
        if not self.exists(doctype, name):
            self.call("POST", f"/api/resource/{doctype}", json={"doctype": doctype, **doc})
            print(f"  + {doctype}: {name}")

    def method(self, name, **data):
        return self.call("POST", f"/api/method/{name}", data=data).get("message")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--admin-password", default="admin")
    ap.add_argument("--i-know-this-is-not-live", action="store_true")
    ap.add_argument("--new-keys", action="store_true", help="make a new API secret (old one stops working)")
    a = ap.parse_args()
    host = urlparse(a.url).hostname
    if host not in ("localhost", "127.0.0.1") and not a.i_know_this_is_not_live:
        sys.exit("Refusing: this script is for a LOCAL copy only.")
    x = Admin(a.url, a.admin_password)

    print("Setup wizard")
    if not x.call("GET", "/api/resource/Company", params={"limit_page_length": 1})["data"]:
        args = {"language": "English", "country": "Pakistan", "timezone": "Asia/Karachi", "currency": "PKR",
                "company_name": COMPANY, "company_abbr": ABBR, "chart_of_accounts": "Standard",
                "fy_start_date": "2026-07-01", "fy_end_date": "2027-06-30", "setup_demo": 0,
                "full_name": "Test Admin", "email": "admin@example.com", "password": a.admin_password}
        x.method("frappe.desk.page.setup_wizard.setup_wizard.setup_complete", args=json.dumps(args))
    company = x.call("GET", "/api/resource/Company", params={"limit_page_length": 1})["data"][0]["name"]

    print("Lead source + client id field (local copy only; live needs your yes)")
    x.ensure("UTM Source", "Field Visit", {"name": "Field Visit", "slug": "field-visit"})
    x.ensure("Custom Field", "Lead-ff_client_id", {"dt": "Lead", "fieldname": "ff_client_id", "label": "FieldPulse ID",
                                                   "fieldtype": "Data", "unique": 1, "read_only": 1,
                                                   "insert_after": "utm_source", "no_copy": 1})

    print("Territories, customer groups, sales persons")
    for name, parent, grp in TERRITORIES:
        x.ensure("Territory", name, {"territory_name": name, "parent_territory": parent, "is_group": grp})
    for g in CUSTOMER_GROUPS:
        x.ensure("Customer Group", g, {"customer_group_name": g, "parent_customer_group": "All Customer Groups"})
    for name, parent, grp in SALES_PERSONS:
        x.ensure("Sales Person", name, {"sales_person_name": name, "parent_sales_person": parent, "is_group": grp,
                                        "enabled": 1})

    print("Items and prices")
    x.ensure("Item Group", "Poultry Products", {"item_group_name": "Poultry Products",
                                                "parent_item_group": "All Item Groups"})
    for code, name, rate in ITEMS:
        x.ensure("Item", code, {"item_code": code, "item_name": name, "item_group": "Poultry Products",
                                "stock_uom": "Nos", "is_stock_item": 1, "is_sales_item": 1,
                                "include_item_in_manufacturing": 0})
        if not x.call("GET", "/api/resource/Item Price", params={"filters": json.dumps(
                [["item_code", "=", code], ["price_list", "=", "Standard Selling"]])})["data"]:
            x.call("POST", "/api/resource/Item Price", json={"item_code": code, "price_list": "Standard Selling",
                                                             "price_list_rate": rate})

    print("Customers")
    existing = {c["customer_name"] for c in x.call("GET", "/api/resource/Customer", params={
        "fields": '["customer_name"]', "limit_page_length": 1000})["data"]}
    for name, grp, terr, mob in CUSTOMERS:
        if name not in existing:
            x.call("POST", "/api/resource/Customer", json={"customer_name": name, "customer_group": grp,
                                                           "territory": terr, "customer_type": "Company",
                                                           "default_price_list": "Standard Selling",
                                                           "mobile_no": mob})
            print(f"  + Customer: {name}")

    print("Integration role and user")
    x.ensure("Role", ROLE, {"role_name": ROLE, "desk_access": 1})
    pm = "frappe.core.page.permission_manager.permission_manager"
    for dt in READ + CREATE:
        perms = x.method(f"{pm}.get_permissions", doctype=dt) or []
        if not any(p["role"] == ROLE and p["permlevel"] == 0 for p in perms):
            x.method(f"{pm}.add", parent=dt, role=ROLE, permlevel=0)  # copies standard perms first
        for ptype in ("read", "report") + (("write", "create") if dt in CREATE else ()):
            x.method(f"{pm}.update", doctype=dt, role=ROLE, permlevel=0, ptype=ptype, value=1)
    if not x.exists("User", API_USER):
        x.call("POST", "/api/resource/User", json={"email": API_USER, "first_name": "FieldForce API",
                                                   "user_type": "System User", "send_welcome_email": 0,
                                                   "roles": [{"role": ROLE}]})
    key = x.call("GET", f"/api/resource/User/{API_USER}")["data"].get("api_key")
    if key and not a.new_keys:
        print(f"\nDone. API key exists ({key}); secret unchanged. Use --new-keys to make a new secret.")
        return
    secret = x.method("frappe.core.doctype.user.user.generate_keys", user=API_USER)["api_secret"]
    key = x.call("GET", f"/api/resource/User/{API_USER}")["data"]["api_key"]
    print("\nDone. Put these in backend/.env:")
    print(f"FP_ERP_URL={a.url}\nFP_ERP_API_KEY={key}\nFP_ERP_API_SECRET={secret}\nFP_ERP_COMPANY={company}")


if __name__ == "__main__":
    main()
