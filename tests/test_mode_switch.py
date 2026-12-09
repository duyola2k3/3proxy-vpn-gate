"""Test chuyen che do vpn/v2ray/direct + tuong thich nguoc servers.json cu.
Chay: python3 -m unittest discover -s tests -v
DRY_RUN=1 nen khong chay that openvpn/v2ray/3proxy; IP duoc mock.
"""
import json
import os
import sys
import tempfile
import unittest

os.environ["DRY_RUN"] = "1"
os.environ["PROXY_PASSWORD"] = "testpass"
os.environ["WEB_PASSWORD"] = ""
os.environ["BOT_TOKEN"] = ""
os.environ["CHAT_ID"] = ""

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import traffic as traffic_mod
import main as main_mod

# Mock IP: khong goi mang that trong test. Mock trong setUp/tearDown
# (khong mock o tam module) de khong o nhiem test file khac dung chung
# module traffic (vd test_ip_auth can ham that).

OVPN_TEXT = ("client\ndev tun\nproto udp\nremote 203.0.113.10 1194\n"
             "resolv-retry infinite\nnobind\npersist-key\npersist-tun\n")

VLESS_LINK = ("vless://11111111-2222-3333-4444-555555555555@5.6.7.8:443"
              "?encryption=none&security=tls&sni=cdn.example.com&type=ws"
              "&path=%2Fvless#SG-1")


def _vg_server(sid="vg-public-vpn-xxx.opengw.net"):
    return {"id": sid, "type": "vpngate", "name": "public-vpn-xxx.opengw.net",
            "hostname": "public-vpn-xxx.opengw.net", "ip": "203.0.113.10",
            "address": "203.0.113.10", "port": None, "proto": "udp",
            "country_long": "Japan", "country_short": "JP",
            "ping": 25, "speed": 50000000, "sessions": 5,
            "config_b64": "", "config_text": OVPN_TEXT}


class _Base(unittest.TestCase):
    def setUp(self):
        self._orig_direct = traffic_mod.get_ip_direct
        self._orig_via_proxy = traffic_mod.get_ip_via_proxy
        traffic_mod.get_ip_direct = lambda: "103.1.2.3"
        traffic_mod.get_ip_via_proxy = lambda *a, **k: "203.0.113.99"
        self.tmp = tempfile.TemporaryDirectory()
        main_mod.DATA_DIR = main_mod.Path(self.tmp.name)
        main_mod.LOGS_DIR = main_mod.DATA_DIR / "logs"
        main_mod.VPN_DIR = main_mod.DATA_DIR / "vpn"
        main_mod.V2RAY_DIR = main_mod.DATA_DIR / "v2ray"
        main_mod.SERVERS_FILE = main_mod.DATA_DIR / "servers.json"
        main_mod.STATE_FILE = main_mod.DATA_DIR / "state.json"
        main_mod.TRAFFIC_FILE = main_mod.DATA_DIR / "traffic.json"
        main_mod.LAST_LIST_FILE = main_mod.VPN_DIR / "last_list.json"
        main_mod.V2RAY_CONFIG = main_mod.V2RAY_DIR / "config.json"
        main_mod.PROXY_CONF = main_mod.DATA_DIR / "3proxy.conf"
        main_mod.PROXY_LOG = main_mod.LOGS_DIR / "3proxy.log"
        main_mod.AUTH_FILE = main_mod.VPN_DIR / "auth.txt"
        main_mod.OPENVPN_LOG = main_mod.LOGS_DIR / "openvpn.log"

    def tearDown(self):
        traffic_mod.get_ip_direct = self._orig_direct
        traffic_mod.get_ip_via_proxy = self._orig_via_proxy
        self.tmp.cleanup()

    def _mgr_with(self, servers, state=None):
        main_mod.SERVERS_FILE.write_text(json.dumps({"servers": servers}))
        if state is not None:
            main_mod.STATE_FILE.write_text(json.dumps(state))
        return main_mod.Manager()


class TestModeSwitch(_Base):
    def test_switch_vpngate_mode_vpn_khong_parent(self):
        mgr = self._mgr_with([_vg_server()])
        ok, msg = mgr.switch_server("vg-public-vpn-xxx.opengw.net")
        self.assertTrue(ok, msg)
        self.assertEqual(mgr.mode, "vpn")
        conf = main_mod.PROXY_CONF.read_text()
        self.assertNotIn("parent 1000 socks5", conf)
        self.assertIn("proxy -p3128", conf)

    def test_switch_v2ray_mode_v2ray_co_parent(self):
        mgr = self._mgr_with([_vg_server()])
        ok, msg = mgr.add_v2ray_server(VLESS_LINK)
        self.assertTrue(ok, msg)
        # add_v2ray khong tu switch vi da co active vpngate? o day chua co
        # active -> server v2ray moi them tu thanh active + mode v2ray
        self.assertEqual(mgr.mode, "v2ray")
        conf = main_mod.PROXY_CONF.read_text()
        self.assertIn("parent 1000 socks5 127.0.0.1 10808", conf)
        st = mgr.get_status()
        self.assertTrue(st["v2ray_running"])
        self.assertFalse(st["vpn_running"])

    def test_switch_qua_lai_vpn_sang_v2ray(self):
        mgr = self._mgr_with([_vg_server()])
        self.assertTrue(mgr.switch_server("vg-public-vpn-xxx.opengw.net")[0])
        self.assertEqual(mgr.mode, "vpn")
        ok, _ = mgr.add_v2ray_server(VLESS_LINK)
        self.assertTrue(ok)
        v2id = [s for s in mgr.servers if s["type"] == "v2ray"][0]["id"]
        ok, msg = mgr.switch_server(v2id)
        self.assertTrue(ok, msg)
        self.assertEqual(mgr.mode, "v2ray")
        self.assertIn("parent 1000 socks5", main_mod.PROXY_CONF.read_text())
        # doi lai vpn: parent phai bien mat
        ok, msg = mgr.switch_server("vg-public-vpn-xxx.opengw.net")
        self.assertTrue(ok, msg)
        self.assertEqual(mgr.mode, "vpn")
        self.assertNotIn("parent 1000 socks5", main_mod.PROXY_CONF.read_text())

    def test_set_mode_direct_dung_ca_hai(self):
        mgr = self._mgr_with([_vg_server()])
        self.assertTrue(mgr.switch_server("vg-public-vpn-xxx.opengw.net")[0])
        mgr.add_v2ray_server(VLESS_LINK)
        ok, msg = mgr.set_mode("direct")
        self.assertTrue(ok, msg)
        self.assertEqual(mgr.mode, "direct")
        st = mgr.get_status()
        self.assertFalse(st["vpn_running"])
        self.assertFalse(st["v2ray_running"])
        self.assertNotIn("parent 1000 socks5", main_mod.PROXY_CONF.read_text())

    def test_set_mode_v2ray_khi_chua_co_server_bao_loi(self):
        mgr = self._mgr_with([_vg_server()])
        ok, msg = mgr.set_mode("v2ray")
        self.assertFalse(ok)
        self.assertIn("V2Ray", msg)

    def test_set_mode_vpn_khi_chua_co_server_bao_loi(self):
        mgr = self._mgr_with([])
        ok, msg = mgr.set_mode("vpn")
        self.assertFalse(ok)
        self.assertIn("VPN Gate", msg)

    def test_delete_active_chuyen_sang_cung_loai(self):
        mgr = self._mgr_with([_vg_server(), _vg_server("vg-khac.opengw.net")])
        mgr.servers[1]["hostname"] = "khac.opengw.net"
        mgr.servers[1]["name"] = "khac.opengw.net"
        mgr.servers[1]["config_text"] = OVPN_TEXT
        mgr._save_servers()
        self.assertTrue(mgr.switch_server("vg-public-vpn-xxx.opengw.net")[0])
        mgr.delete_server("vg-public-vpn-xxx.opengw.net")
        self.assertEqual(mgr.mode, "vpn")
        self.assertEqual(mgr.active_id, "vg-khac.opengw.net")

    def test_delete_het_server_ve_direct(self):
        mgr = self._mgr_with([_vg_server()])
        self.assertTrue(mgr.switch_server("vg-public-vpn-xxx.opengw.net")[0])
        mgr.delete_server("vg-public-vpn-xxx.opengw.net")
        self.assertEqual(mgr.mode, "direct")
        self.assertIsNone(mgr.active_id)


class TestBackwardCompat(_Base):
    def test_load_servers_v1_khong_type_thanh_vpngate(self):
        old = [{"id": "vg-public-vpn-xxx.opengw.net",
                "hostname": "public-vpn-xxx.opengw.net",
                "ip": "203.0.113.10", "country_long": "Japan",
                "ping": 25, "speed": 50000000, "sessions": 5,
                "config_b64": "", "config_text": ""}]
        mgr = self._mgr_with(old, {"active_id": "vg-public-vpn-xxx.opengw.net",
                                   "mode": "vpn"})
        self.assertEqual(mgr.servers[0]["type"], "vpngate")
        self.assertEqual(mgr.mode, "vpn")

    def test_load_servers_v2ray_cu_thanh_v2ray(self):
        old = [{"id": "vd-1", "name": "SG-1", "protocol": "vless",
                "address": "5.6.7.8", "port": 443,
                "uuid": "11111111-2222-3333-4444-555555555555",
                "security": "tls", "network": "ws"}]
        mgr = self._mgr_with(old, {"active_id": "vd-1", "mode": "v2ray"})
        self.assertEqual(mgr.servers[0]["type"], "v2ray")
        self.assertEqual(mgr.mode, "v2ray")

    def test_load_custom_cu_thanh_custom_ovpn(self):
        old = [{"id": "custom-vi-du-01", "type": "custom",
                "name": "Server rieng", "address": "198.51.100.20",
                "port": 1194, "config_text": OVPN_TEXT}]
        mgr = self._mgr_with(old)
        self.assertEqual(mgr.servers[0]["type"], "custom-ovpn")
        self.assertEqual(main_mod.server_mode(mgr.servers[0]), "vpn")


if __name__ == "__main__":
    unittest.main()
