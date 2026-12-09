"""Unit test cho app/vpngate_lib.py. Chi dung unittest stdlib, khong goi mang that
(tru test fetch dung mock). Chay: python3 -m unittest discover -s tests -v
"""
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import vpngate_lib
from vpngate_lib import (build_ovpn_file, decode_config, fetch_vpngate_list,
                         parse_ovpn, parse_vpngate_csv, validate_ovpn)

OVPN_SAMPLE = """client
dev tun
proto udp
remote 203.0.113.10 1194
resolv-retry infinite
nobind
persist-key
persist-tun
"""

OVPN_TCP = """client
dev tun
proto tcp
remote vpn.example.com 443 tcp
"""

B64_SAMPLE = base64.b64encode(OVPN_SAMPLE.encode()).decode()

CSV_SAMPLE = "\n".join([
    "*vpn_servers",
    "public-vpn-1.opengw.net,203.0.113.10,100000,12,50000000,Japan,JP,5,100,1000,1000000,0,TestOp,," + B64_SAMPLE,
    "public-vpn-2.opengw.net,198.51.100.20,90000,45,30000000,United States,US,10,200,2000,2000000,0,TestOp2,," + base64.b64encode(OVPN_TCP.encode()).decode(),
    "dong-loi-thieu-cot,1.2.3.4,100",
    "*2026-12-09 00:00:00",
])


class TestParseCsv(unittest.TestCase):
    def test_parse_2_rows_skip_header_footer_and_bad_row(self):
        servers = parse_vpngate_csv(CSV_SAMPLE)
        self.assertEqual(len(servers), 2)
        s1, s2 = servers
        self.assertEqual(s1["id"], "public-vpn-1.opengw.net")
        self.assertEqual(s1["hostname"], "public-vpn-1.opengw.net")
        self.assertEqual(s1["ip"], "203.0.113.10")
        self.assertEqual(s1["country_long"], "Japan")
        self.assertEqual(s1["country_short"], "JP")
        self.assertEqual(s1["ping"], 12)
        self.assertEqual(s1["speed"], 50000000)
        self.assertEqual(s1["score"], 100000)
        self.assertEqual(s1["sessions"], 5)
        self.assertEqual(s1["operator"], "TestOp")
        self.assertEqual(s2["country_long"], "United States")
        self.assertEqual(s2["ping"], 45)

    def test_parse_empty_and_garbage(self):
        self.assertEqual(parse_vpngate_csv(""), [])
        self.assertEqual(parse_vpngate_csv(None), [])
        self.assertEqual(parse_vpngate_csv("*chi co header\n*footer"), [])
        self.assertEqual(parse_vpngate_csv("khong,du,cot"), [])

    def test_decode_config_roundtrip(self):
        text = decode_config(B64_SAMPLE)
        self.assertIn("remote 203.0.113.10 1194", text)
        self.assertIn("client", text)

    def test_decode_config_bad_base64(self):
        self.assertEqual(decode_config("!!!khong-phai-base64!!!"), "")
        self.assertEqual(decode_config(""), "")

    def test_config_text_in_parsed_server(self):
        s = parse_vpngate_csv(CSV_SAMPLE)[0]
        self.assertIn("remote 203.0.113.10 1194", s["config_text"])


class TestParseOvpn(unittest.TestCase):
    def test_parse_udp(self):
        info = parse_ovpn(OVPN_SAMPLE)
        self.assertEqual(info["address"], "203.0.113.10")
        self.assertEqual(info["port"], 1194)
        self.assertEqual(info["proto"], "udp")

    def test_parse_tcp_with_proto_in_remote(self):
        info = parse_ovpn(OVPN_TCP)
        self.assertEqual(info["address"], "vpn.example.com")
        self.assertEqual(info["port"], 443)
        self.assertEqual(info["proto"], "tcp")

    def test_parse_no_remote(self):
        info = parse_ovpn("client\ndev tun\nproto udp\n")
        self.assertIsNone(info["address"])
        self.assertIsNone(info["port"])

    def test_validate_ok(self):
        ok, err = validate_ovpn(OVPN_SAMPLE)
        self.assertTrue(ok)
        self.assertEqual(err, "")

    def test_validate_missing_remote(self):
        ok, err = validate_ovpn("client\ndev tun\nproto udp\n")
        self.assertFalse(ok)
        self.assertIn("remote", err)

    def test_validate_missing_client(self):
        ok, err = validate_ovpn("dev tun\nremote 203.0.113.10 1194\n")
        self.assertFalse(ok)
        self.assertIn("client", err)

    def test_build_ovpn_file(self):
        import tempfile
        server = {"config_b64": B64_SAMPLE}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "test.ovpn")
            out = build_ovpn_file(server, path)
            self.assertEqual(out, path)
            with open(path) as f:
                self.assertIn("remote 203.0.113.10 1194", f.read())

    def test_build_ovpn_file_no_config(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(build_ovpn_file({}, os.path.join(d, "x.ovpn")))
            self.assertIsNone(build_ovpn_file({"config_b64": "!!!x"}, os.path.join(d, "y.ovpn")))


class TestFetchMock(unittest.TestCase):
    def test_fetch_with_mock_no_real_network(self):
        import urllib.request
        real = urllib.request.urlopen

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return CSV_SAMPLE.encode()

        urllib.request.urlopen = lambda req, timeout=30: FakeResp()
        try:
            servers = fetch_vpngate_list("https://example.invalid/api/iphone/")
        finally:
            urllib.request.urlopen = real
        self.assertEqual(len(servers), 2)
        self.assertEqual(servers[0]["country_long"], "Japan")

    def test_fetch_network_error_returns_empty(self):
        import urllib.request
        real = urllib.request.urlopen
        urllib.request.urlopen = lambda req, timeout=30: (_ for _ in ()).throw(OSError("mang loi"))
        try:
            self.assertEqual(fetch_vpngate_list("https://example.invalid/"), [])
        finally:
            urllib.request.urlopen = real


class TestFilterSort(unittest.TestCase):
    def test_filter_by_country(self):
        servers = parse_vpngate_csv(CSV_SAMPLE)
        jp = [s for s in servers if s["country_long"] == "Japan"]
        self.assertEqual(len(jp), 1)
        self.assertEqual(jp[0]["ip"], "203.0.113.10")
        us = [s for s in servers if s["country_short"] == "US"]
        self.assertEqual(len(us), 1)

    def test_sort_by_ping(self):
        servers = parse_vpngate_csv(CSV_SAMPLE)
        ordered = sorted(servers, key=lambda s: s["ping"])
        self.assertEqual(ordered[0]["country_long"], "Japan")
        self.assertEqual(ordered[1]["country_long"], "United States")
        self.assertLess(ordered[0]["ping"], ordered[1]["ping"])

    def test_sort_by_speed_desc(self):
        servers = parse_vpngate_csv(CSV_SAMPLE)
        ordered = sorted(servers, key=lambda s: -s["speed"])
        self.assertEqual(ordered[0]["country_long"], "Japan")


if __name__ == "__main__":
    unittest.main()
