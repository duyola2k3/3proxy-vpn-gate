"""Test web that: 401 + header Connection: close, /api/status co auth,
loi manager -> 500 JSON. Khoi dong web that voi manager gia toi thieu.
Chay: python3 -m unittest discover -s tests -v
"""
import base64
import http.client
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import web as web_mod


def _status_sample():
    return {
        "mode": "vpn", "mode_label": "VPN Gate", "active_id": "vg-x",
        "active_name": "public-vpn-39 - Japan", "active_country": "Japan",
        "active_type": "vpngate", "servers": [], "countries": ["Japan"],
        "ip_direct": "116.101.175.144", "ip_exit": "219.100.37.233",
        "vpn_running": True, "v2ray_running": False, "proxy_running": True,
        "traffic": {"today": "1.00 MB", "total": "2.00 MB",
                    "last10m": "100.00 KB", "source": "3proxy-log"},
        "notify_interval": 600, "last_list_at": None, "uptime_sec": 60,
    }


class _FakeManager:
    web_password = "x"

    def get_status(self):
        return _status_sample()


class TestWebCompat(unittest.TestCase):
    def setUp(self):
        self.mgr = _FakeManager()
        self.srv = web_mod.serve_web(self.mgr, 0)
        self.port = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def _get(self, path, auth=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if auth:
            headers["Authorization"] = "Basic " + base64.b64encode(
                auth.encode()).decode()
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        body = resp.read()
        headers_out = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, headers_out, body

    def test_khong_auth_tra_401_va_connection_close(self):
        status, headers, body = self._get("/api/status")
        self.assertEqual(status, 401)
        self.assertEqual(headers.get("connection"), "close")
        self.assertEqual(body, b"")
        self.assertIn("basic", headers.get("www-authenticate", "").lower())

    def test_co_auth_tra_200_json_du_truong(self):
        status, headers, body = self._get("/api/status", auth="admin:x")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("connection"), "close")
        data = json.loads(body.decode())
        for key in ("mode", "mode_label", "active_name", "ip_direct",
                    "ip_exit", "traffic", "servers"):
            self.assertIn(key, data, "thieu truong %s" % key)
        self.assertEqual(data["mode"], "vpn")
        self.assertEqual(data["ip_exit"], "219.100.37.233")

    def test_sai_mat_khau_van_401(self):
        status, _, _ = self._get("/api/status", auth="admin:sai")
        self.assertEqual(status, 401)

    def test_trang_chu_chua_js_xu_ly_401(self):
        status, headers, body = self._get("/", auth="admin:x")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("connection"), "close")
        html = body.decode()
        self.assertIn("Chưa đăng nhập (401)", html)
        self.assertIn("Lỗi tải trạng thái", html)
        self.assertIn("Lỗi HTTP", html)

    def test_manager_loi_tra_500_json_co_error(self):
        def _boom():
            raise RuntimeError("boom-test")

        self.mgr.get_status = _boom
        status, headers, body = self._get("/api/status", auth="admin:x")
        self.assertEqual(status, 500)
        self.assertEqual(headers.get("connection"), "close")
        data = json.loads(body.decode())
        self.assertIn("boom-test", data.get("error", ""))


if __name__ == "__main__":
    unittest.main()
