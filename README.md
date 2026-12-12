# FieldPulse

Field force app for the animal health sales team, linked to ERPNext.
Plan: `ERPNEXT-INTEGRATION-PLAN.md` (in the project folder).

| Folder | What |
|---|---|
| `backend/` | Python API (FastAPI) + worker + PostgreSQL. Logins, roles, attendance, visits, leads, orders, ERPNext sync |
| `erpnext-dev/` | Local ERPNext copy (v16.52.1, same as live) + sample data script. **Never point at live** |
| `app/` | Flutter mobile app: login, offline attendance (selfie + GPS), visit, order, lead. See `app/README.md` |

## Quick start (developer PC with Docker Desktop, 16 GB RAM)

1. Local ERPNext:
   ```
   cd erpnext-dev
   docker compose -p erp up -d          # first start takes ~5 min
   pip install httpx
   python seed_erpnext.py               # sample data + API key; prints the .env lines
   ```
   Open http://localhost:8080 , login `Administrator` / `admin`.
2. Backend:
   ```
   cd backend
   copy .env.example .env               # paste the key/secret from step 1
   docker compose up -d --build         # API on http://localhost:8000/docs
   docker compose exec api python -m fieldpulse.cli create-admin admin "Admin" <password>
   ```
3. Tests:
   ```
   pip install -r requirements.txt
   python -m pytest                     # unit tests with a fake ERPNext
   # plus the real local ERPNext:
   set FP_IT_ERP_URL=http://localhost:8080 & set FP_IT_KEY=... & set FP_IT_SECRET=... & set FP_IT_COMPANY=Prix Pharma Test
   python -m pytest
   ```

## API in one view (http://localhost:8000/docs)

- `POST /auth/login` (username, password, device_id) -> access + refresh JWT. Reps are bound to one phone.
- `GET /masters?since=` customers (rep's territories only), items, prices
- `POST /attendance` in/out, time, GPS, selfie (JPEG base64, max 400 KB)
- `POST /visits` check-in, check-out, discussion, products detailed
- `POST /leads` -> ERPNext Lead
- `POST /orders` -> ERPNext **draft** Sales Order (rate from ERPNext price list)
- Admin: users, `/admin/sync/pull`, `/admin/sync/push`, `/admin/failed`, `/admin/retry/...`, `/admin/sync-log`

Every POST carries a `client_id` (UUID made on the phone). Sending the same thing again never makes a duplicate,
in the backend or in ERPNext.
