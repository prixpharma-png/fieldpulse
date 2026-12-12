"""In-memory stand-in for the ERPNext REST API, with fault injection."""
import json
from urllib.parse import unquote

import httpx


class FakeERP:
    def __init__(self):
        self.docs = {"Sales Order": [], "Lead": [], "Customer": [], "Item": [], "Item Price": [],
                     "Territory": [], "Sales Person": [], "Deleted Document": []}
        self.inserts = 0
        self.lose_reply_next_insert = False   # insert happens, but the reply is lost (timeout)
        self.down = False                     # network unreachable

    def _match(self, doc, filters):
        for f, op, val in filters:
            v = doc.get(f)
            if op == "=" and v != val: return False
            if op == ">=" and not (v is not None and v >= val): return False
            if op == "in" and v not in val: return False
        return True

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("network down", request=request)
        path = unquote(request.url.path)
        if not path.startswith("/api/resource/"):
            return httpx.Response(404, json={"message": "not found"})
        doctype = path[len("/api/resource/"):]
        if request.method == "GET":
            filters = json.loads(request.url.params.get("filters", "[]"))
            fields = json.loads(request.url.params.get("fields", '["name"]'))
            rows = [{k: d.get(k) for k in fields} for d in self.docs[doctype] if self._match(d, filters)]
            start = int(request.url.params.get("limit_start", 0))
            size = int(request.url.params.get("limit_page_length", 20))
            return httpx.Response(200, json={"data": rows[start:start + size]})
        if request.method == "POST":
            doc = json.loads(request.content)
            self.inserts += 1
            prefix = "SAL-ORD-2026-" if doctype == "Sales Order" else "CRM-LEAD-2026-"
            doc["name"] = f"{prefix}{len(self.docs[doctype]) + 1:05d}"
            doc.setdefault("status", "Draft" if doctype == "Sales Order" else "Lead")
            doc.setdefault("docstatus", 0)
            doc.setdefault("grand_total", 1000.0)
            self.docs[doctype].append(doc)
            if self.lose_reply_next_insert:
                self.lose_reply_next_insert = False
                raise httpx.ReadTimeout("reply lost", request=request)
            return httpx.Response(200, json={"data": doc})
        return httpx.Response(405)

    def client(self):
        from fieldpulse.erp import ERPClient
        return ERPClient(base_url="http://erp.test", api_key="k", api_secret="s", host_header="",
                         transport=httpx.MockTransport(self.handler))
