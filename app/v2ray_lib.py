"""Parse link V2Ray (vmess / vless / trojan / ss) va build config v2ray-core.

Server dict (luu trong data/servers.json):
  id, name, protocol, address, port,
  uuid (vmess/vless), password (trojan/ss), method (ss),
  aid, security (none/tls/reality), sni, network (tcp/ws/grpc/h2),
  path, host, service_name, flow, fp, alpn, pbk, sid, raw (link goc)
"""
import base64
import json
import urllib.parse
import uuid


def _b64d(s):
    s = s.strip().replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s)


def _b64d_str(s):
    return _b64d(s).decode("utf-8", "ignore")


def new_id():
    return uuid.uuid4().hex[:8]


def _q(url):
    return {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}


def _parse_vmess(link):
    data = json.loads(_b64d_str(link[len("vmess://"):]))
    return {
        "protocol": "vmess",
        "name": data.get("ps") or data.get("add") or "VMess",
        "address": data.get("add", ""),
        "port": int(data.get("port") or 0),
        "uuid": data.get("id", ""),
        "aid": int(data.get("aid") or 0),
        "method": data.get("scy") or "auto",
        "security": (data.get("tls") or "none").lower(),
        "sni": data.get("sni") or "",
        "network": (data.get("net") or "tcp").lower(),
        "path": data.get("path") or "",
        "host": data.get("host") or "",
        "fp": data.get("fp") or "",
        "alpn": [x for x in (data.get("alpn") or "").split(",") if x],
    }


def _parse_vless(link):
    u = urllib.parse.urlparse(link)
    q = _q(u)
    return {
        "protocol": "vless",
        "name": urllib.parse.unquote(u.fragment or u.hostname or "VLESS"),
        "address": u.hostname or "",
        "port": u.port or 0,
        "uuid": urllib.parse.unquote(u.username or ""),
        "security": (q.get("security") or "none").lower(),
        "sni": q.get("sni") or "",
        "network": (q.get("type") or "tcp").lower(),
        "path": urllib.parse.unquote(q.get("path") or ""),
        "host": q.get("host") or "",
        "service_name": q.get("serviceName") or "",
        "flow": q.get("flow") or "",
        "fp": q.get("fp") or "",
        "alpn": [x for x in (q.get("alpn") or "").split(",") if x],
        "pbk": q.get("pbk") or "",
        "sid": q.get("sid") or "",
    }


def _parse_trojan(link):
    u = urllib.parse.urlparse(link)
    q = _q(u)
    return {
        "protocol": "trojan",
        "name": urllib.parse.unquote(u.fragment or u.hostname or "Trojan"),
        "address": u.hostname or "",
        "port": u.port or 0,
        "password": urllib.parse.unquote(u.username or ""),
        "security": (q.get("security") or "tls").lower(),
        "sni": q.get("sni") or "",
        "network": (q.get("type") or "tcp").lower(),
        "path": urllib.parse.unquote(q.get("path") or ""),
        "host": q.get("host") or "",
        "service_name": q.get("serviceName") or "",
        "fp": q.get("fp") or "",
        "alpn": [x for x in (q.get("alpn") or "").split(",") if x],
    }


def _parse_ss(link):
    rest = link[len("ss://"):]
    name = "Shadowsocks"
    if "#" in rest:
        rest, frag = rest.split("#", 1)
        name = urllib.parse.unquote(frag) or name
    if "@" in rest:  # dang SIP002: base64(method:password)@host:port
        user_b64, hostport = rest.rsplit("@", 1)
        user = _b64d_str(user_b64)
        method, _, password = user.partition(":")
        host, _, port = hostport.partition(":")
    else:  # dang cu: base64(method:password@host:port)
        decoded = _b64d_str(rest)
        if "@" not in decoded:
            raise ValueError("Link ss khong dung dinh dang")
        user, hostport = decoded.rsplit("@", 1)
        method, _, password = user.partition(":")
        host, _, port = hostport.partition(":")
    return {
        "protocol": "shadowsocks",
        "name": name,
        "address": host,
        "port": int(port or 0),
        "password": password,
        "method": method or "aes-256-gcm",
    }


def parse_link(link):
    """Tra ve server dict (chua co id). Raise ValueError neu link sai."""
    link = (link or "").strip()
    if not link:
        raise ValueError("Link trong")
    scheme = link.split("://", 1)[0].lower()
    if scheme == "vmess":
        s = _parse_vmess(link)
    elif scheme == "vless":
        s = _parse_vless(link)
    elif scheme == "trojan":
        s = _parse_trojan(link)
    elif scheme == "ss":
        s = _parse_ss(link)
    else:
        raise ValueError("Khong ho tro %s:// (chi vmess/vless/trojan/ss)" % scheme)
    if not s.get("address") or not s.get("port"):
        raise ValueError("Link thieu dia chi hoac cong")
    if s["protocol"] in ("vmess", "vless") and not s.get("uuid"):
        raise ValueError("Link thieu UUID")
    s["id"] = new_id()
    s["raw"] = link
    return s


def parse_subscription(text):
    """Giai ma noi dung subscription (base64 hoac text thuong) -> list link."""
    text = (text or "").strip()
    if not text:
        return []
    if "://" not in text:
        try:
            text = _b64d_str(text)
        except Exception:
            pass
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def build_stream_settings(s):
    net = (s.get("network") or "tcp").lower()
    sec = (s.get("security") or "none").lower()
    ss = {"network": net}
    if net == "ws":
        headers = {}
        if s.get("host"):
            headers["Host"] = s["host"]
        ss["wsSettings"] = {"path": s.get("path") or "/", "headers": headers}
    elif net == "grpc":
        ss["grpcSettings"] = {"serviceName": s.get("service_name") or "",
                              "multiMode": False}
    elif net in ("h2", "http"):
        ss["httpSettings"] = {"path": s.get("path") or "/",
                              "host": [s["host"]] if s.get("host") else []}
    if sec == "tls":
        tls = {"serverName": s.get("sni") or s.get("address", "")}
        if s.get("fp"):
            tls["fingerprint"] = s["fp"]
        if s.get("alpn"):
            tls["alpn"] = s["alpn"]
        ss["security"] = "tls"
        ss["tlsSettings"] = tls
    elif sec == "reality":
        ss["security"] = "reality"
        ss["realitySettings"] = {
            "serverName": s.get("sni") or s.get("address", ""),
            "publicKey": s.get("pbk") or "",
            "shortId": s.get("sid") or "",
            "fingerprint": s.get("fp") or "chrome",
        }
    return ss


def build_outbound(s):
    """Server dict -> outbound v2ray. None = di thang (freedom)."""
    if not s:
        return {"protocol": "freedom", "tag": "proxy"}
    proto = s["protocol"]
    stream = build_stream_settings(s)
    if proto == "vmess":
        return {"protocol": "vmess", "tag": "proxy",
                "settings": {"vnext": [{"address": s["address"], "port": int(s["port"]),
                                        "users": [{"id": s["uuid"],
                                                   "alterId": int(s.get("aid") or 0),
                                                   "security": s.get("method") or "auto"}]}]},
                "streamSettings": stream}
    if proto == "vless":
        user = {"id": s["uuid"], "encryption": "none"}
        if s.get("flow"):
            user["flow"] = s["flow"]
        return {"protocol": "vless", "tag": "proxy",
                "settings": {"vnext": [{"address": s["address"], "port": int(s["port"]),
                                        "users": [user]}]},
                "streamSettings": stream}
    if proto == "trojan":
        s2 = dict(s)
        if not s2.get("security"):
            s2["security"] = "tls"
        if not s2.get("sni"):
            s2["sni"] = s2["address"]
        return {"protocol": "trojan", "tag": "proxy",
                "settings": {"servers": [{"address": s2["address"], "port": int(s2["port"]),
                                          "password": s2.get("password", "")}]},
                "streamSettings": build_stream_settings(s2)}
    if proto == "shadowsocks":
        return {"protocol": "shadowsocks", "tag": "proxy",
                "settings": {"servers": [{"address": s["address"], "port": int(s["port"]),
                                          "method": s.get("method") or "aes-256-gcm",
                                          "password": s.get("password", "")}]},
                "streamSettings": stream}
    raise ValueError("Protocol khong ho tro: %s" % proto)


def build_config(server):
    """Server dict hoac None (direct) -> config v2ray-core day du."""
    return {
        "log": {"loglevel": "warning",
                "access": "/data/logs/v2ray-access.log",
                "error": "/data/logs/v2ray-error.log"},
        "inbounds": [{
            "port": 10808, "listen": "127.0.0.1", "protocol": "socks",
            "settings": {"auth": "noauth", "udp": True},
            "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
        }],
        "outbounds": [
            build_outbound(server),
            {"protocol": "freedom", "tag": "direct"},
            {"protocol": "blackhole", "tag": "block"},
        ],
        "routing": {"rules": [
            {"type": "field", "ip": ["geoip:private"], "outboundTag": "direct"},
        ]},
    }
