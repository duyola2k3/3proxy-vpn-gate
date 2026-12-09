"""Dem luu luong 3proxy + lay IP cong (truc tiep va qua proxy).

3proxy duoc cau hinh logformat "%Y-%m-%d %H:%M:%S %U %C %I %O"
nen 2 so cuoi moi dong log la byte vao / byte ra. Neu log khong doc
duoc (sai dinh dang, logformat bi bo) thi doi sang dem qua
/proc/net/dev cua interface chinh - van la luu luong thuc chay qua container.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

IP_URLS = ["https://api.ipify.org", "https://ifconfig.me/ip",
           "https://icanhazip.com", "https://checkip.amazonaws.com"]


def format_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.2f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0
    return "%.2f TB" % n


def parse_3proxy_log(path):
    """Tra ve (bytes_in, bytes_out, so_dong). Dong loi bo qua."""
    total_in = total_out = lines = 0
    try:
        with open(path, "r", errors="ignore") as f:
            for line in f:
                parts = line.split()
                if len(parts) < 2:
                    continue
                try:
                    out_b = int(parts[-1])
                    in_b = int(parts[-2])
                except ValueError:
                    continue
                if in_b < 0 or out_b < 0 or in_b > 10**13 or out_b > 10**13:
                    continue
                total_in += in_b
                total_out += out_b
                lines += 1
    except FileNotFoundError:
        return 0, 0, 0
    return total_in, total_out, lines


def read_iface_bytes():
    """(rx, tx) cua eth0, neu khong co thi interface dau tien (tru lo)."""
    try:
        with open("/proc/net/dev") as f:
            rows = f.read().splitlines()[2:]
    except FileNotFoundError:
        return 0, 0
    fallback = None
    for row in rows:
        if ":" not in row:
            continue
        name, rest = row.split(":", 1)
        vals = rest.split()
        if len(vals) < 16:
            continue
        rx, tx = int(vals[0]), int(vals[8])
        if name.strip() == "eth0":
            return rx, tx
        if fallback is None and name.strip() != "lo":
            fallback = (rx, tx)
    return fallback or (0, 0)


def _fetch_ip(url, opener=None, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "proxy-vpngate/2.0"})
    if opener is not None:
        with opener.open(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "ignore").strip()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore").strip()


def get_ip_direct():
    for url in IP_URLS:
        try:
            ip = _fetch_ip(url)
            if ip and len(ip) < 64 and " " not in ip:
                return ip
        except Exception:
            continue
    return None


def get_ip_via_proxy(proxy_host="127.0.0.1", proxy_port=3128,
                     username=None, password=None):
    """IP ra ngoai sau khi di qua 3proxy -> OpenVPN VPN Gate (IP cua server VPN Gate).

    3proxy cau hinh `auth strong` nen phai kem tai khoan (username/password),
    khong thi 3proxy tra 407 va khong lay duoc IP. Userinfo duoc quote
    (safe="") de ky tu dac biet trong mat khau (@ : / ...) khong pha URL.
    Khong truyen auth thi van chay nhu cu (URL khong co userinfo).
    """
    if username:
        userinfo = urllib.parse.quote(str(username), safe="")
        if password:
            userinfo += ":" + urllib.parse.quote(str(password), safe="")
        proxy = "http://%s@%s:%d" % (userinfo, proxy_host, proxy_port)
    else:
        proxy = "http://%s:%d" % (proxy_host, proxy_port)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    for url in IP_URLS:
        try:
            ip = _fetch_ip(url, opener=opener, timeout=15)
            if ip and len(ip) < 64 and " " not in ip:
                return ip
        except Exception:
            continue
    return None


class TrafficTracker:
    """Ghi nhan luy ke luu luong, luu vao file json de song sot khi restart."""

    def __init__(self, state_path, log_path):
        self.state_path = Path(state_path)
        self.log_path = Path(log_path)
        self.data = {"source": None, "baseline_in": 0, "baseline_out": 0,
                     "total_in": 0, "total_out": 0, "today": "",
                     "today_in": 0, "today_out": 0,
                     "last_report_in": 0, "last_report_out": 0,
                     "last_report_at": 0}
        try:
            saved = json.loads(self.state_path.read_text())
            if isinstance(saved, dict):
                self.data.update(saved)
        except Exception:
            pass

    def _save(self):
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(self.data))
        except Exception:
            pass

    def update(self):
        today = date.today().isoformat()
        if self.data.get("today") != today:
            self.data["today"] = today
            self.data["today_in"] = 0
            self.data["today_out"] = 0
        log_in, log_out, nlines = parse_3proxy_log(self.log_path)
        if nlines > 0:
            cur_in, cur_out, source = log_in, log_out, "3proxy-log"
        else:
            cur_in, cur_out = read_iface_bytes()
            source = "iface"
        if self.data.get("source") != source:
            # Doi nguon dem (vd log moi co sau khi restart): chot moc moi
            self.data["source"] = source
            self.data["baseline_in"] = cur_in
            self.data["baseline_out"] = cur_out
            self._save()
            return self.snapshot()
        base_in = self.data.get("baseline_in", 0)
        base_out = self.data.get("baseline_out", 0)
        # Log rotate / counter reset: so hien tai nho hon moc -> tinh tu 0
        d_in = cur_in - base_in if cur_in >= base_in else cur_in
        d_out = cur_out - base_out if cur_out >= base_out else cur_out
        if d_in or d_out:
            self.data["total_in"] += d_in
            self.data["total_out"] += d_out
            self.data["today_in"] += d_in
            self.data["today_out"] += d_out
            self.data["baseline_in"] = cur_in
            self.data["baseline_out"] = cur_out
            self._save()
        return self.snapshot()

    def snapshot(self):
        return {"total_in": self.data["total_in"],
                "total_out": self.data["total_out"],
                "today_in": self.data["today_in"],
                "today_out": self.data["today_out"],
                "today_total": self.data["today_in"] + self.data["today_out"],
                "source": self.data.get("source"),
                "last_report_at": self.data.get("last_report_at", 0)}

    def since_last_report(self):
        d_in = self.data["total_in"] - self.data.get("last_report_in", 0)
        d_out = self.data["total_out"] - self.data.get("last_report_out", 0)
        return max(0, d_in), max(0, d_out)

    def mark_reported(self):
        self.data["last_report_in"] = self.data["total_in"]
        self.data["last_report_out"] = self.data["total_out"]
        self.data["last_report_at"] = int(time.time())
        self._save()
