"""The mock API over real HTTP on a free port. Standard library only:  python -m unittest -v"""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import server  # noqa: E402


class Api:
    def __init__(self, api_key=None):
        self.server = server.make_server("127.0.0.1", 0, api_key)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class OrdersTest(unittest.TestCase):
    def setUp(self):
        server._refunds.clear()
        server._requests.clear()
        self.api = Api()

    def tearDown(self):
        self.api.close()

    def test_lookup(self):
        status, order = self.api.call("GET", "/orders/nw-1002")
        self.assertEqual(status, 200)
        self.assertEqual(order["status"], "delivered")
        self.assertFalse(order["refunded"])
        self.assertEqual(self.api.call("GET", "/orders/NW-9")[0], 404)

    def test_refund_once(self):
        status, refund = self.api.call("POST", "/orders/NW-1003/refund", {"reason": "never arrived"})
        self.assertEqual(status, 201)
        self.assertTrue(refund["refund_id"].startswith("RF-"))
        self.assertEqual(self.api.call("POST", "/orders/NW-1003/refund", {"reason": "again"})[0], 409)
        self.assertTrue(self.api.call("GET", "/orders/NW-1003")[1]["refunded"])
        self.assertEqual(self.api.call("GET", "/refunds")[1]["count"], 1)
        self.assertEqual(self.api.call("DELETE", "/refunds")[1]["cleared"], 1)

    def test_a_body_that_isnt_json_becomes_the_reason(self):
        req = urllib.request.Request(self.api.base + "/orders/NW-1002/refund", data=b"arrived damaged", method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(json.loads(resp.read())["reason"], "arrived damaged")

    def test_openapi_lists_both_operations(self):
        spec = self.api.call("GET", "/openapi.json")[1]
        ops = {op["operationId"] for path in spec["paths"].values() for op in path.values()}
        self.assertEqual(ops, {"lookup_order", "refund_order"})


class ApiKeyTest(unittest.TestCase):
    def setUp(self):
        self.api = Api(api_key="k3y")

    def tearDown(self):
        self.api.close()

    def test_key_needed_for_orders_not_health(self):
        self.assertEqual(self.api.call("GET", "/health")[0], 200)
        self.assertEqual(self.api.call("GET", "/orders/NW-1001")[0], 401)
        self.assertEqual(self.api.call("GET", "/orders/NW-1001", headers={"X-Api-Key": "wrong"})[0], 401)
        self.assertEqual(self.api.call("GET", "/orders/NW-1001", headers={"X-Api-Key": "k3y"})[0], 200)


if __name__ == "__main__":
    unittest.main()
