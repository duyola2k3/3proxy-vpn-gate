"""Test get_ip_via_proxy() kem auth 3proxy (loi IP ra ngoai "?" o v2.1.0).

3proxy cau hinh `auth strong` nen goi proxy khong kem user/pass se bi
tra 407. Test mock build_opener/urlopen, khong goi mang that.
Chay: python3 -m unittest discover -s tests -v
"""
import importlib
import sys
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, __import__("os").path.join(
    __import__("os").path.dirname(__file__), "..", "app"))
import traffic as traffic_mod


class TestGetIpViaProxyAuth(unittest.TestCase):
    def setUp(self):
        # Dam bao dung ham that (file test khac co the da mock no).
        importlib.reload(traffic_mod)


def _capture_proxy():
    """Tra ve (dict chua proxy url, ham fake build_opener)."""
    captured = {}

    def fake_build_opener(*handlers):
        for h in handlers:
            if isinstance(h, urllib.request.ProxyHandler):
                captured.update(h.proxies)
        return mock.Mock()

    return captured, fake_build_opener


class TestGetIpViaProxyAuth(unittest.TestCase):
    def test_auth_duoc_gui_dung_proxy_url(self):
        captured, fake = _capture_proxy()
        with mock.patch("urllib.request.build_opener", fake):
            with mock.patch.object(traffic_mod, "_fetch_ip",
                                   return_value="203.0.113.99"):
                ip = traffic_mod.get_ip_via_proxy(
                    username="duyoka", password="secret123")
        self.assertEqual(ip, "203.0.113.99")
        self.assertEqual(captured["http"],
                         "http://duyoka:secret123@127.0.0.1:3128")
        self.assertEqual(captured["https"],
                         "http://duyoka:secret123@127.0.0.1:3128")

    def test_mat_khau_chua_ky_tu_dac_biet_duoc_quote(self):
        # Mat khau "p@ss:word/123": @ : / phai duoc quote, khong thi URL vo.
        captured, fake = _capture_proxy()
        with mock.patch("urllib.request.build_opener", fake):
            with mock.patch.object(traffic_mod, "_fetch_ip",
                                   return_value="203.0.113.99"):
                traffic_mod.get_ip_via_proxy(
                    username="duyoka", password="p@ss:word/123")
        self.assertEqual(captured["http"],
                         "http://duyoka:p%40ss%3Aword%2F123@127.0.0.1:3128")

    def test_khong_auth_url_khong_co_userinfo(self):
        captured, fake = _capture_proxy()
        with mock.patch("urllib.request.build_opener", fake):
            with mock.patch.object(traffic_mod, "_fetch_ip",
                                   return_value="203.0.113.99"):
                ip = traffic_mod.get_ip_via_proxy()
        self.assertEqual(ip, "203.0.113.99")
        self.assertEqual(captured["http"], "http://127.0.0.1:3128")
        self.assertNotIn("@", captured["http"])

    def test_chi_username_khong_password(self):
        captured, fake = _capture_proxy()
        with mock.patch("urllib.request.build_opener", fake):
            with mock.patch.object(traffic_mod, "_fetch_ip",
                                   return_value="203.0.113.99"):
                traffic_mod.get_ip_via_proxy(username="duyoka")
        self.assertEqual(captured["http"], "http://duyoka@127.0.0.1:3128")

    def test_proxy_tra_407_ham_tra_none_chu_khong_raise(self):
        # Gia lap 3proxy tra 407 (sai/thieu auth): ham thu het URL roi tra None.
        err = urllib.error.HTTPError("https://api.ipify.org", 407,
                                     "Proxy Authentication Required",
                                     hdrs=None, fp=None)
        with mock.patch.object(traffic_mod, "_fetch_ip", side_effect=err):
            self.assertIsNone(traffic_mod.get_ip_via_proxy(
                username="duyoka", password="sai"))


if __name__ == "__main__":
    unittest.main()
