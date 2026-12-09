"""Thu vien VPN Gate (vpngate.net): tai + parse danh sach server OpenVPN.

API: https://www.vpngate.net/api/iphone/ tra ve CSV, cac cot:
HostName,IP,Score,Ping,Speed,CountryLong,CountryShort,NumVpnSessions,
Uptime,TotalUsers,TotalTraffic,LogType,Operator,Message,
OpenVPN_ConfigData_Base64

Dong dau tien bat dau bang '*' la header, dong cuoi bat dau bang '*'
la footer - bo qua ca hai. Chi dung Python stdlib, khong raise lung tung:
CSV loi / base64 loi thi bo dong do, tra ve danh sach rong neu tai loi.
"""
import base64
import binascii
import csv
import io
import urllib.request

VPNGATE_API_URL = "https://www.vpngate.net/api/iphone/"
USER_AGENT = "proxy-vpngate/2.0"

# Thu tu cot theo API VPN Gate (15 cot)
_COLUMNS = ("hostname", "ip", "score", "ping", "speed", "country_long",
            "country_short", "sessions", "uptime", "total_users",
            "total_traffic", "log_type", "operator", "message", "config_b64")


def _to_int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def parse_vpngate_csv(text):
    """Parse text CSV cua VPN Gate -> list dict server.

    Moi server: id (= hostname), hostname, ip, country_long,
    country_short, ping (ms, int), speed (bps, int), score (int),
    sessions (int), uptime, operator, config_b64, config_text.
    Dong loi (thieu cot, so khong parse duoc) thi bo qua, khong raise.
    """
    servers = []
    if not text:
        return servers
    for raw_line in text.splitlines():
        line = raw_line.strip()
        # Dong '*' = header/footer cua API, dong '#' = dong tieu de cot.
        if not line or line.startswith("*") or line.startswith("#"):
            continue
        try:
            row = next(csv.reader(io.StringIO(line)))
        except Exception:
            continue
        if len(row) < len(_COLUMNS):
            continue
        row = [c.strip() for c in row]
        data = dict(zip(_COLUMNS, row))
        hostname = data.get("hostname") or ""
        ip = data.get("ip") or ""
        # IP that phai co dau '.' (loai dong tieu de lot vao day neu co)
        if not hostname or not ip or "." not in ip:
            continue
        config_b64 = data.get("config_b64") or ""
        servers.append({
            "id": hostname,
            "hostname": hostname,
            "ip": ip,
            "score": _to_int(data.get("score")),
            "ping": _to_int(data.get("ping")),
            "speed": _to_int(data.get("speed")),
            "country_long": data.get("country_long") or "",
            "country_short": data.get("country_short") or "",
            "sessions": _to_int(data.get("sessions")),
            "uptime": _to_int(data.get("uptime")),
            "operator": data.get("operator") or "",
            "config_b64": config_b64,
            "config_text": decode_config(config_b64),
        })
    return servers


def decode_config(b64):
    """Giai ma base64 -> noi dung file .ovpn (str). Loi thi tra ''."""
    if not b64:
        return ""
    try:
        padded = b64.strip()
        padded += "=" * (-len(padded) % 4)
        raw = base64.b64decode(padded, validate=True)
        return raw.decode("utf-8", "ignore")
    except (binascii.Error, ValueError, TypeError):
        return ""


def parse_ovpn(text):
    """Lay thong tin ket noi tu noi dung .ovpn.

    Tra ve {"address", "port", "proto"} tu dong remote dau tien
    (remote <host> <port> [proto]) va dong proto (neu co).
    Khong tim thay remote thi address/port la None.
    """
    address = None
    port = None
    proto = None
    if not text:
        return {"address": None, "port": None, "proto": None}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "proto" and len(parts) >= 2:
            proto = parts[1].lower()
        elif parts[0] == "remote" and len(parts) >= 3 and address is None:
            address = parts[1]
            try:
                port = int(parts[2])
            except ValueError:
                port = None
            if len(parts) >= 4:
                proto = parts[3].lower()
    return {"address": address, "port": port, "proto": proto}


def validate_ovpn(text):
    """Kiem tra noi dung .ovpn co dung duoc khong.

    Tra ve (ok, loi): bat buoc co dong 'client' va it nhat 1 dong
    'remote <host> <port>'. Thieu thi tra False + ly do.
    """
    if not text or not text.strip():
        return False, "Noi dung .ovpn trong."
    has_client = False
    remote = parse_ovpn(text)
    for raw in text.splitlines():
        line = raw.strip()
        if line == "client" or line.startswith("client "):
            has_client = True
            break
    if not has_client:
        return False, "Thieu dong 'client' trong file .ovpn."
    if not remote.get("address") or not remote.get("port"):
        return False, "Thieu dong 'remote <host> <port>' trong file .ovpn."
    return True, ""


def build_ovpn_file(server, path):
    """Ghi file .ovpn cho 1 server vao `path`.

    Lay config tu server["config_text"] (neu co) hoac giai ma
    server["config_b64"]. Tra ve duong dan (str) neu ghi duoc,
    None neu khong co config / ghi loi.
    """
    from pathlib import Path
    config = (server or {}).get("config_text") or ""
    if not config:
        config = decode_config((server or {}).get("config_b64") or "")
    if not config:
        return None
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(config, encoding="utf-8")
        return str(p)
    except Exception:
        return None


def fetch_vpngate_list(url=VPNGATE_API_URL, timeout=30):
    """Tai danh sach server VPN Gate, tra ve list dict (rong neu loi).

    Khong raise: loi mang / HTTP / CSV deu tra [].
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8", "ignore")
        return parse_vpngate_csv(text)
    except Exception:
        return []
