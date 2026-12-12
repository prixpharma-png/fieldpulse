"""Thin client for the Frappe/ERPNext REST API (token auth)."""
import json
from typing import Any

import httpx

from .config import settings


class ERPError(Exception):
    def __init__(self, msg: str, status: int | None = None, retryable: bool = True):
        super().__init__(msg)
        self.status = status
        self.retryable = retryable


class ERPClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, api_secret: str | None = None,
                 host_header: str | None = None, transport: httpx.BaseTransport | None = None,
                 timeout: float | None = None):
        headers = {"Authorization": f"token {api_key or settings.erp_api_key}:{api_secret or settings.erp_api_secret}",
                   "Accept": "application/json"}
        host = host_header if host_header is not None else settings.erp_host_header
        if host:
            headers["Host"] = host
        self.http = httpx.Client(base_url=(base_url or settings.erp_url).rstrip("/"), headers=headers,
                                 timeout=timeout or settings.erp_timeout_seconds, transport=transport)

    def close(self):
        self.http.close()

    # -- low level --
    def _call(self, method: str, path: str, **kw) -> Any:
        try:
            r = self.http.request(method, path, **kw)
        except httpx.HTTPError as e:  # network down, timeout, reset...
            raise ERPError(f"network: {e.__class__.__name__}: {e}", retryable=True)
        if r.status_code >= 400:
            raise ERPError(self._error_text(r), status=r.status_code,
                           retryable=r.status_code in (408, 429) or r.status_code >= 500)
        return r.json()

    @staticmethod
    def _error_text(r: httpx.Response) -> str:
        try:
            body = r.json()
        except ValueError:
            return f"HTTP {r.status_code}: {r.text[:300]}"
        msg = body.get("exception") or body.get("message") or ""
        if body.get("_server_messages"):
            try:
                msgs = [json.loads(m).get("message", m) for m in json.loads(body["_server_messages"])]
                msg = " | ".join(msgs) or msg
            except (ValueError, AttributeError):
                pass
        return f"HTTP {r.status_code}: {str(msg)[:500]}"

    # -- resources --
    def list(self, doctype: str, fields: list[str], filters: list | None = None, order_by: str | None = None,
             page: int = 500) -> list[dict]:
        out, start = [], 0
        while True:
            params = {"fields": json.dumps(fields), "limit_page_length": page, "limit_start": start}
            if filters:
                params["filters"] = json.dumps(filters)
            if order_by:
                params["order_by"] = order_by
            rows = self._call("GET", f"/api/resource/{doctype}", params=params)["data"]
            out.extend(rows)
            if len(rows) < page:
                return out
            start += page

    def get(self, doctype: str, name: str) -> dict:
        return self._call("GET", f"/api/resource/{doctype}/{name}")["data"]

    def insert(self, doctype: str, doc: dict) -> dict:
        return self._call("POST", f"/api/resource/{doctype}", json=doc)["data"]

    def method(self, name: str, **params) -> Any:
        return self._call("GET", f"/api/method/{name}", params=params).get("message")
