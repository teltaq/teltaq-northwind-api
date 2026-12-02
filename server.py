"""Northwind Orders API: a tiny mock order system to connect Teltaq agents to.

Endpoints (an OpenAPI document is served at /openapi.json):

* ``GET  /orders/{order_id}``         look up an order (backs the read-only ``lookup_order`` tool)
* ``POST /orders/{order_id}/refund``  issue a refund, once per order (backs ``refund_order``, a side effect)
* ``GET  /refunds``                   what reached the server, to check what an agent actually did
* ``DELETE /refunds``                 reset refunds and the request log
* ``GET  /requests``                  every request received, newest last
* ``GET  /health``

Standard library only. Data lives in memory and resets on restart.

Settings (environment variables):
* ``NORTHWIND_API_KEY``  when set, /orders and /refunds need the header ``X-Api-Key: <key>``
* ``PORT``               port (default 8790)

Run:  python server.py                  (http://127.0.0.1:8790)
      python server.py --host 0.0.0.0   (accept connections from other machines, e.g. in a container)
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import threading
import urllib.parse
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

ORDERS: Dict[str, Dict[str, Any]] = {
    "NW-1001": {"order_id": "NW-1001", "status": "shipped", "item": "Contactless card reader", "total": "GBP 24.99",
                "carrier": "Royal Mail", "estimated_delivery": "5 December 2026"},
    "NW-1002": {"order_id": "NW-1002", "status": "delivered", "item": "Leather card holder", "total": "GBP 12.00",
                "carrier": "DPD", "delivered_on": "28 November 2026",
                "note": "Customer reported the parcel arrived damaged."},
    "NW-1003": {"order_id": "NW-1003", "status": "lost in transit", "item": "Travel wallet", "total": "GBP 18.50",
                "carrier": "Evri", "note": "Carrier has no scan since 20 November 2026."},
    "NW-1004": {"order_id": "NW-1004", "status": "processing", "item": "Desk organiser", "total": "GBP 32.00",
                "note": "Waiting for stock; expected to ship within 3 working days."},
    "NW-1005": {"order_id": "NW-1005", "status": "delivered", "item": "Notebook set", "total": "GBP 9.50",
                "carrier": "Royal Mail", "delivered_on": "1 December 2026"},
}

_ORDER_RE = re.compile(r"^/orders/([^/]+)$")
_REFUND_RE = re.compile(r"^/orders/([^/]+)/refund$")
_MAX_LOG = 500
_PROTECTED = ("/orders/", "/refunds", "/requests")

_lock = threading.Lock()
_refunds: List[Dict[str, Any]] = []
_requests: List[Dict[str, Any]] = []

OPENAPI: Dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "Northwind Orders API", "version": "1.0.0",
             "description": "A mock order system for trying Teltaq agents with HTTP tools."},
    "components": {"securitySchemes": {"apiKey": {"type": "apiKey", "in": "header", "name": "X-Api-Key"}}},
    "security": [{"apiKey": []}],
    "paths": {
        "/orders/{order_id}": {"get": {
            "operationId": "lookup_order",
            "summary": "Look up an order by its number (e.g. NW-1001)",
            "parameters": [{"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}],
            "responses": {"200": {"description": "The order"}, "404": {"description": "order_not_found"}},
        }},
        "/orders/{order_id}/refund": {"post": {
            "operationId": "refund_order",
            "summary": "Issue a refund for an order (once per order)",
            "parameters": [{"name": "order_id", "in": "path", "required": True, "schema": {"type": "string"}}],
            "requestBody": {"content": {"application/json": {"schema": {
                "type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}}}},
            "responses": {"201": {"description": "Refund issued"}, "404": {"description": "order_not_found"},
                          "409": {"description": "already_refunded"}},
        }},
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise(order_id: str) -> str:
    return urllib.parse.unquote(order_id).strip().upper()


class Handler(BaseHTTPRequestHandler):
    server_version = "NorthwindOrders/1.0"
    api_key: Optional[str] = None

    # --- plumbing -------------------------------------------------------------

    def _send(self, status: int, body: Any) -> None:
        data = json.dumps(body, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> Tuple[Dict[str, Any], str]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""
        if not raw.strip():
            return {}, raw
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {"reason": raw.strip()}, raw  # a filled-in body template may not be valid JSON
        return (parsed if isinstance(parsed, dict) else {"value": parsed}), raw

    def _log(self, body: str = "") -> None:
        entry = {"at": _now(), "method": self.command, "path": self.path}
        if body:
            entry["body"] = body[:500]
        with _lock:
            _requests.append(entry)
            del _requests[:-_MAX_LOG]

    def _allowed(self, path: str) -> bool:
        """With NORTHWIND_API_KEY set, everything but /health and /openapi.json needs X-Api-Key."""
        if not self.api_key or not path.startswith(_PROTECTED):
            return True
        given = (self.headers.get("X-Api-Key") or "").encode()
        if hmac.compare_digest(given, self.api_key.encode()):
            return True
        self._send(401, {"error": "unauthorized", "message": "Send the X-Api-Key header."})
        return False

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{_now()}] {self.address_string()} {fmt % args}", flush=True)

    # --- routes ---------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        path = self.path.split("?", 1)[0]
        if path == "/health":
            return self._send(200, {"ok": True})
        if path == "/openapi.json":
            return self._send(200, OPENAPI)
        if not self._allowed(path):
            return None
        self._log()
        if path == "/refunds":
            with _lock:
                return self._send(200, {"count": len(_refunds), "refunds": list(_refunds)})
        if path == "/requests":
            with _lock:
                return self._send(200, {"count": len(_requests), "requests": list(_requests)})
        match = _ORDER_RE.match(path)
        if match:
            order = ORDERS.get(_normalise(match.group(1)))
            if order is None:
                return self._send(404, {"error": "order_not_found", "message": f"No order {_normalise(match.group(1))} exists."})
            with _lock:
                refunded = any(r["order_id"] == order["order_id"] for r in _refunds)
            return self._send(200, {**order, "refunded": refunded})
        return self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if not self._allowed(path):
            return None
        body, raw = self._body()
        self._log(raw)
        match = _REFUND_RE.match(path)
        if not match:
            return self._send(404, {"error": "not_found"})
        order_id = _normalise(match.group(1))
        order = ORDERS.get(order_id)
        if order is None:
            return self._send(404, {"error": "order_not_found", "message": f"No order {order_id} exists."})
        with _lock:
            if any(r["order_id"] == order_id for r in _refunds):
                return self._send(409, {"error": "already_refunded", "message": f"Order {order_id} has already been refunded."})
            refund = {"refund_id": f"RF-{uuid.uuid4().hex[:8].upper()}", "order_id": order_id, "amount": order["total"],
                      "reason": str(body.get("reason") or "")[:300], "status": "refund_issued", "at": _now()}
            _refunds.append(refund)
        print(f"*** REFUND RECEIVED: {refund['refund_id']} for {order_id} ***", flush=True)
        return self._send(201, refund)

    def do_DELETE(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if not self._allowed(path):
            return None
        self._log()
        if path == "/refunds":
            with _lock:
                cleared = len(_refunds)
                _refunds.clear()
                _requests.clear()
            return self._send(200, {"cleared": cleared})
        return self._send(404, {"error": "not_found"})


def make_server(host: str, port: int, api_key: Optional[str]) -> ThreadingHTTPServer:
    handler = type("NorthwindHandler", (Handler,), {"api_key": api_key or None})
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8790")))
    args = parser.parse_args()
    api_key = os.environ.get("NORTHWIND_API_KEY")
    server = make_server(args.host, args.port, api_key)
    print(f"Northwind Orders API on http://{args.host}:{args.port}  (orders: {', '.join(ORDERS)}; "
          f"API key {'required' if api_key else 'off'})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
