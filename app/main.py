#!/usr/bin/env python3
"""Quan ly 1 container: 3proxy -> OpenVPN (VPN Gate) / V2Ray / Direct.
- 3 che do, chi 1 che do chay tai 1 thoi diem:
  * vpn:    3proxy -> OpenVPN tun0 (VPN Gate) -> IP server VPN Gate
  * v2ray:  3proxy -> V2Ray socks 127.0.0.1:10808 -> IP server V2Ray
  * direct: 3proxy -> thang IP VPS (ca OpenVPN va V2Ray deu dung)
- Web doi che do / server, bot Telegram bao luu luong moi NOTIFY_INTERVAL
  giay (mac dinh 600 = 10 phut). Chi dung Python stdlib.
"""
import json
import os
import random
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram as tg
import traffic as traffic_mod
import v2ray_lib
import vpngate_lib
from v2ray_lib import build_config, parse_link, parse_subscription
from vpngate_lib import build_ovpn_file, decode_config, fetch_vpngate_list, parse_ovpn, validate_ovpn
from web import serve_web

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
LOGS_DIR = DATA_DIR / "logs"
VPN_DIR = DATA_DIR / "vpn"
V2RAY_DIR = DATA_DIR / "v2ray"
SERVERS_FILE = DATA_DIR / "servers.json"
STATE_FILE = DATA_DIR / "state.json"
TRAFFIC_FILE = DATA_DIR / "traffic.json"
LAST_LIST_FILE = VPN_DIR / "last_list.json"
V2RAY_CONFIG = V2RAY_DIR / "config.json"
PROXY_CONF = DATA_DIR / "3proxy.conf"
PROXY_LOG = LOGS_DIR / "3proxy.log"
AUTH_FILE = VPN_DIR / "auth.txt"
OPENVPN_LOG = LOGS_DIR / "openvpn.log"

PROXY_LOGIN = os.environ.get("PROXY_LOGIN", "duyoka")
PROXY_PASSWORD = os.environ.get("PROXY_PASSWORD", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()
WEB_PORT = int(os.environ.get("WEB_PORT", "8080") or 8080)
WEB_PASSWORD = os.environ.get("WEB_PASSWORD", "")
NOTIFY_INTERVAL = int(os.environ.get("NOTIFY_INTERVAL", "600") or 600)
VPNGATE_API_URL = os.environ.get("VPNGATE_API_URL", vpngate_lib.VPNGATE_API_URL).strip()
SUB_URL = os.environ.get("SUB_URL", "").strip()
DRY_RUN = os.environ.get("DRY_RUN", "") in ("1", "true", "yes")
OPENVPN_BIN = os.environ.get("OPENVPN_BIN", "/usr/sbin/openvpn")
V2RAY_BIN = os.environ.get("V2RAY_BIN", "/usr/local/bin/v2ray")
PROXY_BIN = os.environ.get("PROXY_BIN", "/usr/local/bin/3proxy")

STARTED_AT = time.time()

MODES = ("vpn", "v2ray", "direct")
# type server -> che do tuong ung
TYPE_TO_MODE = {"vpngate": "vpn", "custom-ovpn": "vpn", "custom": "vpn",
                "v2ray": "v2ray"}


def log(msg):
    print("[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg), flush=True)


def normalize_server(s):
    """Dien type cho server cu (tuong thich nguoc).

    - servers.json v1.0 (VPN Gate): khong co type, co hostname/id vg-* -> vpngate
    - servers.json 3proxy-v2ray: khong co type, co protocol -> v2ray
    - type "custom" (v1.0) -> "custom-ovpn"
    """
    if not isinstance(s, dict):
        return s
    t = s.get("type")
    if t == "custom":
        s["type"] = "custom-ovpn"
        return s
    if t in TYPE_TO_MODE:
        return s
    if s.get("protocol"):
        s["type"] = "v2ray"
    elif (s.get("id") or "").startswith("custom-") or s.get("config_text"):
        # Server rieng .ovpn cu (co config_text, khong co protocol)
        s["type"] = "custom-ovpn"
    else:
        s["type"] = "vpngate"
    return s


def server_mode(s):
    if not s:
        return "direct"
    return TYPE_TO_MODE.get(s.get("type"), "vpn")


def is_ovpn_server(s):
    return server_mode(s) == "vpn"


class Manager:
    def __init__(self):
        self.lock = threading.Lock()
        self.web_password = WEB_PASSWORD
        self.servers = []
        self.active_id = None
        self.mode = "direct"  # vpn | v2ray | direct
        self.last_list_at = None
        self.last_list = []
        self.openvpn_proc = None
        self.v2ray_proc = None
        self.proxy_proc = None
        self.traffic = traffic_mod.TrafficTracker(TRAFFIC_FILE, PROXY_LOG)
        self.ip_cache = {"direct": None, "exit": None, "at": 0}
        self.last_switch = None
        self._load()
        self._load_state()
        self._load_last_list()

    # ---------- luu / tai trang thai ----------
    def _load(self):
        try:
            data = json.loads(SERVERS_FILE.read_text())
            raw = data.get("servers", []) if isinstance(data, dict) else data
            self.servers = [normalize_server(s) for s in raw]
        except Exception:
            self.servers = []

    def _save_servers(self):
        SERVERS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SERVERS_FILE.write_text(json.dumps({"servers": self.servers},
                                           ensure_ascii=False, indent=1))

    def _load_state(self):
        try:
            st = json.loads(STATE_FILE.read_text())
            self.active_id = st.get("active_id")
            self.mode = st.get("mode", "direct")
            self.last_list_at = st.get("last_list_at")
        except Exception:
            pass
        if self.mode not in MODES:
            self.mode = "direct"
        # active_id cu chi toi server khong dung che do da luu -> sua theo type
        if self.active_id:
            s = next((x for x in self.servers if x.get("id") == self.active_id), None)
            if s is None:
                self.active_id = None
                self.mode = "direct"
            elif self.mode == "direct":
                pass
            elif server_mode(s) != self.mode:
                self.mode = server_mode(s)
        if not self.active_id:
            self.mode = "direct"

    def _save_state(self):
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(
            {"active_id": self.active_id, "mode": self.mode,
             "last_list_at": self.last_list_at}, indent=1))

    def _load_last_list(self):
        try:
            data = json.loads(LAST_LIST_FILE.read_text())
            self.last_list = data.get("servers", []) if isinstance(data, dict) else data
        except Exception:
            self.last_list = []

    def _save_last_list(self):
        try:
            LAST_LIST_FILE.parent.mkdir(parents=True, exist_ok=True)
            LAST_LIST_FILE.write_text(json.dumps({"servers": self.last_list},
                                                 ensure_ascii=False))
        except Exception:
            pass

    def active_server(self):
        if self.mode == "direct":
            return None
        for s in self.servers:
            if s.get("id") == self.active_id:
                return s
        return None

    def _find(self, sid):
        for s in self.servers:
            if s.get("id") == sid:
                return s
        return None

    def mode_label(self):
        return {"vpn": "VPN Gate", "v2ray": "V2Ray",
                "direct": "Direct (IP VPS)"}.get(self.mode, self.mode)

    def active_name(self):
        if self.mode == "direct":
            return "Direct (IP VPS, khong qua VPN/V2Ray)"
        s = self.active_server()
        if not s:
            return "(chua chon server)"
        name = s.get("name") or s.get("hostname") or "?"
        country = s.get("country_long") or ""
        return "%s%s" % (name, (" - " + country) if country else "")

    def active_country(self):
        s = self.active_server()
        return (s or {}).get("country_long") or ""

    def active_type(self):
        s = self.active_server()
        return (s or {}).get("type") or ""

    # ---------- file .ovpn / auth ----------
    def ensure_auth(self):
        """Tai khoan mac dinh cua VPN Gate la vpn / vpn."""
        try:
            VPN_DIR.mkdir(parents=True, exist_ok=True)
            AUTH_FILE.write_text("vpn\nvpn\n")
            try:
                os.chmod(AUTH_FILE, 0o600)
            except Exception:
                pass
            return True
        except Exception as e:
            log("Khong ghi duoc file auth VPN Gate: %s" % e)
            return False

    def _ovpn_path(self, server):
        return VPN_DIR / ("%s.ovpn" % server.get("id"))

    def _ensure_ovpn(self, server):
        """Dam bao co file .ovpn cho server, tra ve (path, loi)."""
        if not server:
            return None, "Khong co server."
        path = self._ovpn_path(server)
        if server.get("type") in ("custom", "custom-ovpn"):
            text = server.get("config_text") or ""
            if not text:
                return None, "Server rieng nay khong co noi dung .ovpn."
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            except Exception as e:
                return None, "Khong ghi duoc file .ovpn: %s" % e
        else:
            if path.exists() and path.stat().st_size > 0:
                pass
            else:
                cfg_server = None
                if server.get("config_b64") or server.get("config_text"):
                    cfg_server = server
                else:
                    for item in self.last_list:
                        if item.get("id") == server.get("hostname") or \
                                item.get("hostname") == server.get("hostname"):
                            cfg_server = item
                            break
                if cfg_server is None:
                    ok, msg = self._fetch_and_merge()
                    if ok:
                        for item in self.last_list:
                            if item.get("hostname") == server.get("hostname"):
                                cfg_server = item
                                server["config_b64"] = item.get("config_b64", "")
                                break
                    if cfg_server is None:
                        return None, ("Khong lay duoc config .ovpn cho server nay. "
                                      "Bam 'Lam moi danh sach VPN Gate' roi thu lai. (%s)" % msg)
                written = build_ovpn_file(cfg_server, path)
                if not written:
                    return None, "Khong giai ma duoc config .ovpn cua server nay."
        try:
            info = parse_ovpn(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception as e:
            return None, "Khong doc duoc file .ovpn: %s" % e
        if info.get("address"):
            server["address"] = info["address"]
        if info.get("port"):
            server["port"] = info["port"]
        if info.get("proto"):
            server["proto"] = info["proto"]
        self._save_servers()
        return str(path), ""

    # ---------- sinh config ----------
    def write_v2ray_config(self):
        V2RAY_DIR.mkdir(parents=True, exist_ok=True)
        cfg = build_config(self.active_server())
        V2RAY_CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=1))
        return cfg

    def write_3proxy_config(self, use_logformat=True):
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        lines = [
            "nserver 8.8.8.8",
            "nserver 1.1.1.1",
            "nscache 65536",
            "timeouts 1 5 30 60 180 1800 15 60",
            "log %s D" % PROXY_LOG,
        ]
        if use_logformat:
            lines.append('logformat "%Y-%m-%d %H:%M:%S %U %C %I %O"')
        lines += [
            "auth strong",
            "users %s:CL:%s" % (PROXY_LOGIN, PROXY_PASSWORD),
            "allow %s" % PROXY_LOGIN,
        ]
        if self.mode == "v2ray" and self.active_server():
            # Moi luu luong 3proxy di qua V2Ray (socks trong container).
            # Che do vpn/direct: khong co parent, luu luong di theo
            # default route (tun0 khi VPN len, IP VPS khi direct).
            lines.append("parent 1000 socks5 127.0.0.1 10808")
        lines += [
            "proxy -p3128 -a",
            "socks -p1080 -a",
        ]
        PROXY_CONF.write_text("\n".join(lines) + "\n")

    # ---------- tien trinh ----------
    def _spawn(self, cmd):
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)

    def _stop(self, proc):
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    @staticmethod
    def _tun_up():
        return Path("/sys/class/net/tun0").exists()

    def vpn_running(self):
        if DRY_RUN:
            return self.mode == "vpn" and self.active_server() is not None
        if self.openvpn_proc is not None and self.openvpn_proc.poll() is None:
            return True
        return self._tun_up()

    def v2ray_running(self):
        if DRY_RUN:
            return self.mode == "v2ray" and self.active_server() is not None
        return self.v2ray_proc is not None and self.v2ray_proc.poll() is None

    def _test_v2ray_config(self):
        if DRY_RUN or not Path(V2RAY_BIN).exists():
            return True, ""
        try:
            r = subprocess.run([V2RAY_BIN, "test", "-config", str(V2RAY_CONFIG)],
                               capture_output=True, text=True, timeout=20)
            if r.returncode == 0:
                return True, ""
            return False, (r.stderr or r.stdout or "loi khong ro")[-300:]
        except Exception as e:
            return False, str(e)

    def start_openvpn(self):
        """Bat OpenVPN toi server dang chon (chi khi mode=vpn)."""
        self._stop(self.openvpn_proc)
        self.openvpn_proc = None
        if self.mode != "vpn" or not self.active_server():
            log("Khong phai che do vpn / chua co server: khong chay openvpn.")
            return True
        server = self.active_server()
        ovpn_path, err = self._ensure_ovpn(server)
        if err:
            log("Khong chuan bi duoc .ovpn: %s" % err)
            return False
        try:
            text = Path(ovpn_path).read_text(encoding="utf-8", errors="ignore")
        except Exception as e:
            log("Khong doc duoc .ovpn: %s" % e)
            return False
        ok, verr = validate_ovpn(text)
        if not ok:
            log("File .ovpn sai: %s" % verr)
            return False
        if not self.ensure_auth():
            return False
        if DRY_RUN:
            log("[DRY_RUN] gia lap chay openvpn toi %s." % server.get("hostname"))
            return True
        if not Path(OPENVPN_BIN).exists():
            log("Khong tim thay openvpn o %s (image chua cai openvpn?)." % OPENVPN_BIN)
            return False
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        self.openvpn_proc = self._spawn(
            [OPENVPN_BIN, "--config", ovpn_path,
             "--auth-user-pass", str(AUTH_FILE),
             "--log", str(OPENVPN_LOG)])
        deadline = time.time() + 30
        tun_up = False
        while time.time() < deadline:
            if self.openvpn_proc.poll() is not None:
                log("OpenVPN thoat ngay sau khi chay (code %s), xem %s."
                    % (self.openvpn_proc.returncode, OPENVPN_LOG))
                self.openvpn_proc = None
                return False
            if self._tun_up():
                tun_up = True
                break
            time.sleep(1)
        if not tun_up:
            log("OpenVPN qua 30s van chua thay tun0, kill va giu server cu.")
            self._stop(self.openvpn_proc)
            self.openvpn_proc = None
            return False
        if self.proxy_proc is not None and self.proxy_proc.poll() is None:
            ip = traffic_mod.get_ip_via_proxy(username=PROXY_LOGIN,
                                              password=PROXY_PASSWORD)
            if ip:
                log("OpenVPN len, IP qua proxy: %s" % ip)
            else:
                log("Canh bao: tun0 len nhung chua lay duoc IP qua proxy, van giu server nay.")
        log("OpenVPN dang chay, server: %s" % self.active_name())
        return True

    def stop_openvpn(self):
        """Tat OpenVPN, doi tun0 bien mat toi da 10s."""
        self._stop(self.openvpn_proc)
        self.openvpn_proc = None
        if DRY_RUN:
            return True
        deadline = time.time() + 10
        while time.time() < deadline:
            if not self._tun_up():
                return True
            time.sleep(1)
        log("Canh bao: sau 10s tun0 van con (co the do route cu).")
        return False

    def start_v2ray(self):
        """Bat V2Ray toi server dang chon (chi khi mode=v2ray)."""
        self._stop(self.v2ray_proc)
        self.v2ray_proc = None
        if self.mode != "v2ray" or not self.active_server():
            log("Khong phai che do v2ray / chua co server: khong chay v2ray.")
            return True
        self.write_v2ray_config()
        ok, err = self._test_v2ray_config()
        if not ok:
            log("Config V2Ray sai, khong khoi dong: %s" % err)
            return False
        if DRY_RUN:
            log("[DRY_RUN] gia lap chay v2ray.")
            return True
        self.v2ray_proc = self._spawn([V2RAY_BIN, "run", "-config", str(V2RAY_CONFIG)])
        time.sleep(1)
        if self.v2ray_proc.poll() is not None:
            log("V2Ray thoat ngay sau khi chay (code %s)." % self.v2ray_proc.returncode)
            self.v2ray_proc = None
            return False
        log("V2Ray dang chay, server: %s" % self.active_name())
        return True

    def stop_v2ray(self):
        self._stop(self.v2ray_proc)
        self.v2ray_proc = None
        return True

    def _stop_tunnels(self):
        """Dung ca OpenVPN va V2Ray (tranh double-hop khi doi che do)."""
        self.stop_openvpn()
        self.stop_v2ray()

    def _start_tunnel(self):
        """Bat dung tunnel theo mode hien tai. Tra ve True neu len."""
        if self.mode == "vpn":
            self.stop_v2ray()
            return self.start_openvpn()
        if self.mode == "v2ray":
            self.stop_openvpn()
            return self.start_v2ray()
        self._stop_tunnels()
        return True

    def start_3proxy(self):
        self._stop(self.proxy_proc)
        self.proxy_proc = None
        self.write_3proxy_config(use_logformat=True)
        if DRY_RUN:
            log("[DRY_RUN] gia lap chay 3proxy.")
            return True
        for use_logformat in (True, False):
            self.write_3proxy_config(use_logformat=use_logformat)
            self.proxy_proc = self._spawn([PROXY_BIN, str(PROXY_CONF)])
            time.sleep(2)
            if self.proxy_proc.poll() is None:
                log("3proxy dang chay (logformat=%s)." % use_logformat)
                return True
            log("3proxy thoat ngay (logformat=%s), thu lai..." % use_logformat)
            self.proxy_proc = None
        log("3proxy khong khoi dong duoc, xem log: %s" % PROXY_LOG)
        return False

    def start_all(self):
        if self.mode == "vpn":
            if not self._start_tunnel():
                log("OpenVPN khong len luc khoi dong - 3proxy van chay, "
                    "luu luong tam di bang IP VPS. Doi server khac tren web.")
        elif self.mode == "v2ray":
            if not self._start_tunnel():
                log("V2Ray khong len luc khoi dong - 3proxy van chay. "
                    "Kiem tra link server tren web.")
        else:
            self._stop_tunnels()
        self.start_3proxy()

    def restart_all(self):
        self._stop_tunnels()
        if self.mode in ("vpn", "v2ray"):
            self._start_tunnel()
        self.start_3proxy()

    # ---------- IP ----------
    def refresh_ips(self):
        # ip_direct chi cap nhat khi mode=direct hoac chua co: khi VPN /
        # V2Ray dang chay thi request truc tiep cung di qua tunnel, khong
        # con la IP VPS nua. IP VPS duoc cache luc khoi dong truoc khi
        # bat tunnel.
        if self.mode == "direct" or not self.ip_cache.get("direct"):
            try:
                ip = traffic_mod.get_ip_direct()
                if ip:
                    self.ip_cache["direct"] = ip
            except Exception:
                pass
        try:
            if self.mode in ("vpn", "v2ray") and self.active_server():
                self.ip_cache["exit"] = traffic_mod.get_ip_via_proxy(
                    username=PROXY_LOGIN, password=PROXY_PASSWORD)
            else:
                self.ip_cache["exit"] = self.ip_cache.get("direct")
        except Exception:
            pass
        self.ip_cache["at"] = time.time()

    # ---------- API cho web ----------
    def get_status(self):
        snap = self.traffic.update()
        d_in, d_out = self.traffic.since_last_report()
        countries = sorted({s.get("country_long") for s in self.servers
                            if s.get("country_long")})
        return {
            "mode": self.mode,
            "mode_label": self.mode_label(),
            "active_id": self.active_id,
            "active_name": self.active_name(),
            "active_country": self.active_country(),
            "active_type": self.active_type(),
            "servers": [self._public(s) for s in self.servers],
            "countries": countries,
            "ip_direct": self.ip_cache.get("direct"),
            "ip_exit": self.ip_cache.get("exit"),
            "vpn_running": self.vpn_running(),
            "v2ray_running": self.v2ray_running(),
            "proxy_running": True if DRY_RUN else (self.proxy_proc is not None and self.proxy_proc.poll() is None),
            "traffic": {
                "today": traffic_mod.format_bytes(snap["today_total"]),
                "total": traffic_mod.format_bytes(snap["total_in"] + snap["total_out"]),
                "last10m": traffic_mod.format_bytes(d_in + d_out),
                "source": snap.get("source"),
            },
            "notify_interval": NOTIFY_INTERVAL,
            "last_list_at": self.last_list_at,
            "uptime_sec": int(time.time() - STARTED_AT),
        }

    @staticmethod
    def _public(s):
        return {"id": s.get("id"), "name": s.get("name"),
                "type": s.get("type"), "protocol": s.get("protocol"),
                "hostname": s.get("hostname"),
                "country_long": s.get("country_long"),
                "country_short": s.get("country_short"),
                "ip": s.get("ip"), "address": s.get("address"),
                "port": s.get("port"), "proto": s.get("proto"),
                "ping": s.get("ping"), "speed": s.get("speed"),
                "sessions": s.get("sessions"), "latency_ms": s.get("latency_ms")}

    # ----- them server -----
    def add_ovpn(self, text, name=""):
        text = (text or "").strip()
        if not text:
            return False, "Chua dan noi dung file .ovpn."
        ok, err = validate_ovpn(text)
        if not ok:
            return False, "File .ovpn sai: %s" % err
        info = parse_ovpn(text)
        name = (name or "").strip() or "%s:%s" % (info["address"], info["port"])
        for old in self.servers:
            if old.get("type") in ("custom", "custom-ovpn") and old.get("address") == info["address"] \
                    and old.get("port") == info["port"]:
                return False, "Server rieng nay da co roi: %s" % old.get("name")
        server = {"id": "custom-" + uuid.uuid4().hex[:8], "type": "custom-ovpn",
                  "name": name, "hostname": info["address"],
                  "address": info["address"], "port": info["port"],
                  "proto": info.get("proto"), "country_long": "Server rieng",
                  "country_short": "", "ip": info["address"],
                  "ping": None, "speed": None, "sessions": None,
                  "config_text": text}
        with self.lock:
            self.servers.append(server)
            self._save_servers()
            if not self.active_id:
                self.active_id = server["id"]
                self.mode = "vpn"
                self._save_state()
        if self.active_id == server["id"]:
            ok, msg = self.switch_server(server["id"])
            return ok, msg
        return True, "Da them server rieng: %s (%s:%s)" % (name, info["address"], info["port"])

    def add_v2ray_server(self, link, name=""):
        """Them server V2Ray bang link (api /api/add). Giu nguyen ban cu."""
        try:
            s = parse_link(link)
        except Exception as e:
            return False, "Link sai: %s" % e
        s["type"] = "v2ray"
        if name.strip():
            s["name"] = name.strip()
        for old in self.servers:
            if old.get("type") == "v2ray" and old.get("address") == s["address"] \
                    and old.get("port") == s["port"] \
                    and old.get("uuid") == s.get("uuid"):
                return False, "Server nay da co roi: %s" % old.get("name")
        with self.lock:
            self.servers.append(s)
            self._save_servers()
            if not self.active_id:
                self.active_id = s["id"]
                self.mode = "v2ray"
                self._save_state()
        if self.active_id == s["id"]:
            ok, msg = self.switch_server(s["id"])
            return ok, msg
        return True, "Da them server V2Ray: %s (%s:%s)" % (s["name"], s["address"], s["port"])

    # giu ten cu cho tuong thich
    add_server = add_v2ray_server

    def update_from_sub(self, url=None):
        url = (url or SUB_URL or "").strip()
        if not url:
            return False, "Chua co link subscription (dat SUB_URL trong .env hoac dan vao o tren)."
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "proxy-vpngate/2.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read().decode("utf-8", "ignore")
        except Exception as e:
            return False, "Khong tai duoc subscription: %s" % e
        links = parse_subscription(text)
        added = skipped = 0
        for link in links:
            try:
                s = parse_link(link)
            except Exception:
                skipped += 1
                continue
            s["type"] = "v2ray"
            if any(o.get("type") == "v2ray" and o.get("address") == s["address"]
                   and o.get("port") == s["port"]
                   and o.get("uuid") == s.get("uuid") for o in self.servers):
                skipped += 1
                continue
            self.servers.append(s)
            added += 1
        self._save_servers()
        return True, "Subscription: them %d server V2Ray moi, bo qua %d (trung/sai)." % (added, skipped)

    # ----- doi / xoa / test -----
    def switch_server(self, sid):
        with self.lock:
            target = self._find(sid)
            if not target:
                return False, "Khong tim thay server."
            new_mode = server_mode(target)
            old_id, old_mode = self.active_id, self.mode
            self.active_id, self.mode = sid, new_mode
            self._save_state()
            self._stop_tunnels()
            if not self._start_tunnel():
                self.active_id, self.mode = old_id, old_mode
                self._save_state()
                self._stop_tunnels()
                if old_mode in ("vpn", "v2ray"):
                    self._start_tunnel()
                self.start_3proxy()
                label = "OpenVPN" if new_mode == "vpn" else "V2Ray"
                return False, ("%s khong chay duoc voi server nay, da ve lai server cu."
                               % label)
            self.start_3proxy()
            self.last_switch = time.time()
        self.refresh_ips()
        label = self.mode_label()
        msg = ("Da doi sang server %s: %s\nIP ra ngoai hien tai: %s"
               % (label, target.get("name"), self.ip_cache.get("exit") or "?"))
        self._send_telegram("<b>🔄 Da doi server %s</b>\nServer: %s%s\nIP ra ngoai: <code>%s</code>"
                            % (self._esc(label), self._esc(target.get("name")),
                               (" (%s)" % self._esc(target.get("country_long") or ""))
                               if target.get("country_long") else "",
                               self._esc(self.ip_cache.get("exit") or "?")))
        return True, msg

    def delete_server(self, sid):
        with self.lock:
            target = self._find(sid)
            was_active = self.active_id == sid
            old_type = (target or {}).get("type") if target else None
            self.servers = [s for s in self.servers if s.get("id") != sid]
            self._save_servers()
            try:
                p = VPN_DIR / ("%s.ovpn" % sid)
                if p.exists():
                    p.unlink()
            except Exception:
                pass
            if was_active:
                same = [s for s in self.servers if s.get("type") == old_type]
                if same:
                    self.active_id = same[0]["id"]
                    self.mode = server_mode(same[0])
                elif self.servers:
                    self.active_id = self.servers[0]["id"]
                    self.mode = server_mode(self.servers[0])
                else:
                    self.active_id = None
                    self.mode = "direct"
                self._save_state()
                self.restart_all()
        return True, "Da xoa server."

    def test_server(self, sid):
        target = self._find(sid)
        if not target:
            return {"ok": False, "error": "Khong tim thay server."}
        if server_mode(target) == "v2ray":
            t0 = time.time()
            try:
                sock = socket.create_connection((target["address"], int(target["port"])), timeout=5)
                sock.close()
                ms = int((time.time() - t0) * 1000)
                target["latency_ms"] = ms
                self._save_servers()
                return {"ok": True,
                        "message": "Ket noi duoc %s:%s trong %dms (chi test TCP, chua chac V2Ray chay dung)." % (target["address"], target["port"], ms)}
            except Exception as e:
                return {"ok": False, "error": "Khong noi duoc %s:%s - %s" % (target["address"], target["port"], e)}
        if not target.get("address") or not target.get("port"):
            with self.lock:
                path, err = self._ensure_ovpn(target)
            if err:
                return {"ok": False, "error": err}
        t0 = time.time()
        try:
            sock = socket.create_connection((target["address"], int(target["port"])), timeout=5)
            sock.close()
            ms = int((time.time() - t0) * 1000)
            target["latency_ms"] = ms
            self._save_servers()
            return {"ok": True,
                    "message": "Ket noi duoc %s:%s trong %dms (chi test TCP, chua chac OpenVPN chay dung)." % (target["address"], target["port"], ms)}
        except Exception as e:
            return {"ok": False, "error": "Khong noi duoc %s:%s - %s" % (target["address"], target["port"], e)}

    def set_mode(self, mode):
        if mode not in MODES:
            return False, "Che do khong hop le."
        with self.lock:
            if mode == "direct":
                self.mode = "direct"
                self._save_state()
                self.restart_all()
            else:
                # Tim server dung loai: uu tien server dang active neu dung loai
                cur = self.active_server() if self.mode != "direct" else self._find(self.active_id)
                target = None
                if cur and server_mode(cur) == mode:
                    target = cur
                else:
                    for s in self.servers:
                        if server_mode(s) == mode:
                            target = s
                            break
                if not target:
                    if mode == "vpn":
                        return False, "Chua co server VPN Gate nao, bam 'Doi ngau nhien' hoac 'Lam moi danh sach VPN Gate' truoc."
                    return False, "Chua co server V2Ray nao, dan link V2Ray vao muc Server V2Ray truoc."
                self.active_id = target["id"]
                self.mode = mode
                self._save_state()
                self.restart_all()
        self.refresh_ips()
        return True, ("Da chuyen sang di thang IP VPS (khong qua VPN/V2Ray)."
                      if mode == "direct"
                      else "Da chuyen sang %s: %s" % (self.mode_label(), self.active_name()))

    # ----- VPN Gate list -----
    def _fetch_and_merge(self):
        """Fetch list VPN Gate roi merge vao self.servers. Khong lay lock
        (nguoi goi giu lock). Tra ve (ok, msg)."""
        fetched = fetch_vpngate_list(VPNGATE_API_URL, timeout=30)
        if not fetched:
            return False, "Khong tai duoc danh sach VPN Gate (mang loi / vpngate.net khong tra loi)."
        by_id = {s.get("id"): s for s in self.servers}
        added = updated = 0
        for item in fetched:
            sid = "vg-" + item["id"]
            old = by_id.get(sid)
            if old is not None:
                for k in ("ping", "speed", "sessions", "score", "ip",
                          "country_long", "country_short", "hostname"):
                    old[k] = item.get(k)
                old["config_b64"] = item.get("config_b64", "")
                old["config_text"] = item.get("config_text", "")
                if old.get("id") != self.active_id:
                    try:
                        p = VPN_DIR / ("%s.ovpn" % sid)
                        if p.exists():
                            p.unlink()
                    except Exception:
                        pass
                updated += 1
            else:
                self.servers.append({
                    "id": sid, "type": "vpngate", "name": item.get("hostname"),
                    "hostname": item.get("hostname"), "ip": item.get("ip"),
                    "address": item.get("ip"), "port": None, "proto": None,
                    "country_long": item.get("country_long"),
                    "country_short": item.get("country_short"),
                    "ping": item.get("ping"), "speed": item.get("speed"),
                    "sessions": item.get("sessions"), "score": item.get("score"),
                    "config_b64": item.get("config_b64", ""),
                    "config_text": item.get("config_text", ""),
                })
                added += 1
        self.last_list = fetched
        self._save_last_list()
        self.last_list_at = datetime.now().strftime("%H:%M %d/%m/%Y")
        self._save_servers()
        self._save_state()
        return True, ("VPN Gate: them %d server moi, cap nhat %d server "
                      "(tong %d server)." % (added, updated, len(self.servers)))

    def refresh_list(self):
        with self.lock:
            return self._fetch_and_merge()

    def random_server(self, country=None):
        cands = [s for s in self.servers
                 if s.get("type") == "vpngate" and s.get("id") != self.active_id]
        if country:
            same = [s for s in cands if s.get("country_long") == country]
            if same:
                cands = same
            else:
                return False, "Khong co server VPN Gate nao o nuoc: %s" % country
        if not cands:
            return False, "Khong co server VPN Gate khac de doi."
        fast = [s for s in cands if (s.get("ping") or 999) < 100]
        pool = fast if fast else cands

        def _key(s):
            return ((s.get("ping") or 999), -(s.get("speed") or 0),
                    (s.get("sessions") or 999))

        pool = sorted(pool, key=_key)[:8]
        pick = random.choice(pool)
        ok, msg = self.switch_server(pick["id"])
        if ok:
            return True, "Da doi ngau nhien sang: %s (%s, ping %sms)\n%s" % (
                pick.get("name"), pick.get("country_long"),
                pick.get("ping"), msg)
        return False, msg

    # ---------- Telegram ----------
    @staticmethod
    def _esc(s):
        import html as _h
        return _h.escape(str(s or ""))

    def _send_telegram(self, text):
        if not BOT_TOKEN or not CHAT_ID:
            return False
        ok, err = tg.send_message(BOT_TOKEN, CHAT_ID, text)
        if not ok:
            log("Gui Telegram loi: %s" % err)
        return ok

    def build_report(self, title):
        self.traffic.update()
        d_in, d_out = self.traffic.since_last_report()
        snap = self.traffic.snapshot()
        now = datetime.now().strftime("%H:%M %d/%m/%Y")
        s = self.active_server()
        country = (" (%s)" % s.get("country_long")) if s and s.get("country_long") else ""
        lines = [
            "<b>%s</b>" % self._esc(title),
            "",
            "🔀 Che do: <b>%s</b>" % self._esc(self.mode_label()),
            "🖥 Server: <b>%s%s</b>" % (self._esc(self.active_name()), self._esc(country)),
            "🌐 IP ra ngoai: <code>%s</code>" % self._esc(self.ip_cache.get("exit") or "?"),
            "🌐 IP VPS: <code>%s</code>" % self._esc(self.ip_cache.get("direct") or "?"),
            "",
            "⬆️ Upload 10p qua: <b>%s</b>" % traffic_mod.format_bytes(d_in),
            "⬇️ Download 10p qua: <b>%s</b>" % traffic_mod.format_bytes(d_out),
            "📦 Tong 10p qua: <b>%s</b>" % traffic_mod.format_bytes(d_in + d_out),
            "📅 Hom nay: <b>%s</b>" % traffic_mod.format_bytes(snap["today_total"]),
            "📊 Tong cong: <b>%s</b>" % traffic_mod.format_bytes(snap["total_in"] + snap["total_out"]),
            "",
            "🔌 HTTP: 3128 | 🧦 SOCKS5: 1080 | 👤 %s" % self._esc(PROXY_LOGIN),
            "🕒 %s" % now,
        ]
        return "\n".join(lines)

    def notify_now(self):
        if not BOT_TOKEN or not CHAT_ID:
            return False, "Chua dat BOT_TOKEN / CHAT_ID trong .env nen khong gui duoc Telegram."
        self.refresh_ips()
        ok = self._send_telegram(self.build_report("📊 Bao cao luu luong 3proxy"))
        if ok:
            self.traffic.mark_reported()
            return True, "Da gui bao cao Telegram."
        return False, "Gui Telegram that bai, xem log container."

    def notifier_loop(self):
        """Moi 60s cap nhat luu luong + IP; moi NOTIFY_INTERVAL gui bao cao."""
        if NOTIFY_INTERVAL < 60:
            interval = 60
        else:
            interval = NOTIFY_INTERVAL
        log("Bot bao luu luong: moi %d giay. %s"
            % (interval, "da cau hinh Telegram." if BOT_TOKEN and CHAT_ID else "CHUA dat BOT_TOKEN/CHAT_ID - chi ghi log."))
        time.sleep(20)
        self.refresh_ips()
        if BOT_TOKEN and CHAT_ID:
            self._send_telegram(self.build_report("✅ 3proxy + VPN Gate + V2Ray da khoi dong"))
            self.traffic.mark_reported()
        last_report = time.time()
        while True:
            time.sleep(60)
            try:
                self.refresh_ips()
                self.traffic.update()
            except Exception as e:
                log("Loi cap nhat dinh ky: %s" % e)
            if time.time() - last_report >= interval:
                last_report = time.time()
                if BOT_TOKEN and CHAT_ID:
                    if self._send_telegram(self.build_report("📊 Luu luong 3proxy - 10 phut qua")):
                        self.traffic.mark_reported()
                else:
                    snap = self.traffic.snapshot()
                    d_in, d_out = self.traffic.since_last_report()
                    log("Luu luong 10p qua: %s (hom nay %s). Chua dat BOT_TOKEN nen khong gui Telegram."
                        % (traffic_mod.format_bytes(d_in + d_out),
                           traffic_mod.format_bytes(snap["today_total"])))
                    self.traffic.mark_reported()


def main():
    if not PROXY_PASSWORD:
        log("CANH BAO: chua dat PROXY_PASSWORD trong .env - 3proxy se dung mat khau rong!")
    mgr = Manager()
    # Cache IP VPS truoc khi bat tunnel (khi tunnel len thi request truc
    # tiep cung di qua tunnel, khong con lay duoc IP VPS nua).
    try:
        ip = traffic_mod.get_ip_direct()
        if ip:
            mgr.ip_cache["direct"] = ip
            log("IP VPS (cache luc khoi dong): %s" % ip)
    except Exception:
        pass
    if SUB_URL:
        try:
            ok, msg = mgr.update_from_sub()
            log("Subscription V2Ray luc khoi dong: %s" % msg)
        except Exception as e:
            log("Subscription V2Ray loi (bo qua): %s" % e)
    if not mgr.servers:
        try:
            ok, msg = mgr.refresh_list()
            log("Tai danh sach VPN Gate luc khoi dong: %s" % msg)
        except Exception as e:
            log("Tai danh sach VPN Gate loi (bo qua): %s" % e)
        if ok and mgr.servers and not mgr.active_id:
            mgr.active_id = mgr.servers[0]["id"]
            mgr.mode = server_mode(mgr.servers[0])
            mgr._save_state()
    mgr.start_all()
    serve_web(mgr, WEB_PORT)
    log("Web doi che do / server chay o cong %d (http://<IP-VPS>:%d)" % (WEB_PORT, WEB_PORT))
    threading.Thread(target=mgr.notifier_loop, daemon=True).start()

    def _stop(signum, frame):
        log("Nhan tin hieu dung, tat 3proxy + openvpn + v2ray...")
        mgr._stop(mgr.openvpn_proc)
        mgr._stop(mgr.v2ray_proc)
        mgr._stop(mgr.proxy_proc)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log("Da san sang: 3proxy 3128/1080 -> VPN Gate / V2Ray / Direct.")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
