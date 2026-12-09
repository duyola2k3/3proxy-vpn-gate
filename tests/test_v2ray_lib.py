"""Test parse link + build config + dem log 3proxy. Chay: python3 -m unittest discover -s tests -v"""
import base64
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import traffic as traffic_mod
import v2ray_lib


def _vmess_link():
    cfg = {"v": "2", "ps": "Test VMess", "add": "1.2.3.4", "port": "443",
           "id": "11111111-2222-3333-4444-555555555555", "aid": "0",
           "scy": "auto", "net": "ws", "type": "none", "host": "example.com",
           "path": "/ws", "tls": "tls", "sni": "example.com"}
    return "vmess://" + base64.b64encode(json.dumps(cfg).encode()).decode()


class TestParse(unittest.TestCase):
    def test_vmess(self):
        s = v2ray_lib.parse_link(_vmess_link())
        self.assertEqual(s["protocol"], "vmess")
        self.assertEqual(s["address"], "1.2.3.4")
        self.assertEqual(s["port"], 443)
        self.assertEqual(s["network"], "ws")
        self.assertEqual(s["security"], "tls")
        out = v2ray_lib.build_outbound(s)
        self.assertEqual(out["protocol"], "vmess")
        self.assertEqual(out["streamSettings"]["wsSettings"]["path"], "/ws")

    def test_vless_tls_ws(self):
        s = v2ray_lib.parse_link(
            "vless://11111111-2222-3333-4444-555555555555@5.6.7.8:443"
            "?encryption=none&security=tls&sni=cdn.example.com&type=ws&path=%2Fvless#SG-1")
        self.assertEqual(s["protocol"], "vless")
        self.assertEqual(s["name"], "SG-1")
        self.assertEqual(s["sni"], "cdn.example.com")
        self.assertEqual(s["path"], "/vless")
        cfg = v2ray_lib.build_config(s)
        self.assertEqual(cfg["inbounds"][0]["port"], 10808)
        self.assertEqual(cfg["outbounds"][0]["protocol"], "vless")
        self.assertEqual(cfg["outbounds"][0]["streamSettings"]["tlsSettings"]["serverName"],
                         "cdn.example.com")

    def test_vless_reality(self):
        s = v2ray_lib.parse_link(
            "vless://11111111-2222-3333-4444-555555555555@5.6.7.8:443"
            "?encryption=none&security=reality&sni=www.microsoft.com&fp=chrome"
            "&pbk=PUBKEY&sid=abcd&type=tcp&flow=xtls-rprx-vision#Reality")
        out = v2ray_lib.build_outbound(s)
        self.assertEqual(out["streamSettings"]["security"], "reality")
        self.assertEqual(out["settings"]["vnext"][0]["users"][0]["flow"], "xtls-rprx-vision")

    def test_trojan(self):
        s = v2ray_lib.parse_link("trojan://matkhau@9.9.9.9:443?sni=trojan.example.com#Trojan-1")
        self.assertEqual(s["protocol"], "trojan")
        self.assertEqual(s["password"], "matkhau")
        out = v2ray_lib.build_outbound(s)
        self.assertEqual(out["streamSettings"]["security"], "tls")

    def test_ss_legacy(self):
        raw = base64.b64encode(b"aes-256-gcm:pass123@10.0.0.1:8388").decode()
        s = v2ray_lib.parse_link("ss://%s#SS-cu" % raw)
        self.assertEqual(s["method"], "aes-256-gcm")
        self.assertEqual(s["address"], "10.0.0.1")

    def test_ss_sip002(self):
        user = base64.b64encode(b"aes-128-gcm:pass456").decode()
        s = v2ray_lib.parse_link("ss://%s@10.0.0.2:8389#SS-moi" % user)
        self.assertEqual(s["address"], "10.0.0.2")
        self.assertEqual(s["port"], 8389)

    def test_bad_link(self):
        with self.assertRaises(ValueError):
            v2ray_lib.parse_link("http://example.com")
        with self.assertRaises(ValueError):
            v2ray_lib.parse_link("vless://@")

    def test_direct_config(self):
        cfg = v2ray_lib.build_config(None)
        self.assertEqual(cfg["outbounds"][0]["protocol"], "freedom")

    def test_subscription(self):
        sub = base64.b64encode(
            ("vless://11111111-2222-3333-4444-555555555555@5.6.7.8:443"
             "?encryption=none&security=tls&type=tcp#Sub-1\n").encode()).decode()
        links = v2ray_lib.parse_subscription(sub)
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith("vless://"))


class TestTraffic(unittest.TestCase):
    def test_parse_log_dung_dinh_dang(self):
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".log") as f:
            f.write("2026-12-07 17:00:01 duyoka 1.2.3.4 1000 2000\n")
            f.write("2026-12-07 17:00:02 duyoka 1.2.3.4 500 700\n")
            f.write("dong loi khong co so\n")
            path = f.name
        tin, tout, n = traffic_mod.parse_3proxy_log(path)
        self.assertEqual((tin, tout, n), (1500, 2700, 2))
        os.unlink(path)

    def test_format_bytes(self):
        self.assertEqual(traffic_mod.format_bytes(500), "500 B")
        self.assertEqual(traffic_mod.format_bytes(2048), "2.00 KB")
        self.assertEqual(traffic_mod.format_bytes(5 * 1024 * 1024), "5.00 MB")

    def test_tracker_cong_don(self):
        with tempfile.TemporaryDirectory() as d:
            logp = os.path.join(d, "3proxy.log")
            statep = os.path.join(d, "traffic.json")
            with open(logp, "w") as f:
                f.write("2026-12-07 17:00:01 duyoka 1.2.3.4 1000 2000\n")
            tr = traffic_mod.TrafficTracker(statep, logp)
            snap = tr.update()
            self.assertEqual(snap["today_total"], 0)  # lan dau chi chot moc
            with open(logp, "a") as f:
                f.write("2026-12-07 17:00:02 duyoka 1.2.3.4 4000 6000\n")
            snap = tr.update()
            self.assertEqual(snap["today_total"], 10000)
            din, dout = tr.since_last_report()
            self.assertEqual(din + dout, 10000)
            tr.mark_reported()
            self.assertEqual(tr.since_last_report(), (0, 0))


if __name__ == "__main__":
    unittest.main()
