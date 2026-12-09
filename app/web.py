"""Web quan ly: doi che do VPN Gate / V2Ray / Direct, doi server, them/xoa
server, xem luu luong + IP. Chi dung http.server cua Python stdlib.
Bao mat: neu dat WEB_PASSWORD thi web hoi Basic Auth (user: admin).
"""
import base64
import html as htmlmod
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>3proxy + VPN Gate + V2Ray</title>
<style>
*{box-sizing:border-box}
body{font-family:system-ui,Arial,sans-serif;background:#111827;color:#e5e7eb;margin:0;padding:14px;max-width:960px}
h1{font-size:22px;margin:0 0 4px}.sub{color:#9ca3af;font-size:13px;margin-bottom:16px}
.card{background:#1f2937;border:1px solid #374151;border-radius:12px;padding:14px;margin-bottom:14px}
.card h2{font-size:16px;margin:0 0 10px}
.big{font-size:20px;font-weight:800;word-break:break-all}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.box{background:#111827;border:1px solid #374151;border-radius:8px;padding:10px}
.box .k{font-size:12px;color:#9ca3af}.box .v{font-size:16px;font-weight:700;margin-top:2px;word-break:break-all}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:8px 6px;border-bottom:1px solid #374151;text-align:left;vertical-align:middle}
tr.active td{background:#14532d}
button{background:#2563eb;color:#fff;border:0;border-radius:8px;padding:10px 14px;cursor:pointer;font-size:15px;font-weight:600}
button.bigbtn{padding:14px 18px;font-size:16px;flex:1 1 45%;min-width:160px}
button.sec{background:#374151}button.danger{background:#b91c1c}button.green{background:#15803d}
button:disabled{opacity:.5;cursor:wait}
input,select,textarea{width:100%;background:#111827;color:#e5e7eb;border:1px solid #4b5563;border-radius:8px;padding:10px;margin:4px 0;font-size:15px}
textarea{min-height:120px;font-family:monospace;font-size:13px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
#msg{white-space:pre-wrap;background:#111827;border:1px solid #374151;border-radius:8px;padding:10px;min-height:20px;font-size:13px}
.badge{display:inline-block;padding:3px 10px;border-radius:99px;font-size:12px;background:#14532d;font-weight:700}
.badge.off{background:#7f1d1d}.badge.direct{background:#713f12}.badge.v2ray{background:#1e40af}
small{color:#9ca3af}
.searchrow{display:flex;gap:8px}.searchrow input{flex:2}.searchrow select{flex:1}
.modebtn.on{outline:3px solid #22c55e}
</style></head><body>
<h1>3proxy + VPN Gate + V2Ray</h1>
<div class="sub">Proxy HTTP <b>3128</b> / SOCKS5 <b>1080</b> &rarr; VPN Gate (mien phi) / V2Ray / Direct.
Chon che do la IP ra ngoai doi theo. Trang tu cap nhat moi 10 giay.</div>

<div class="card"><h2>Dang chay</h2>
<div class="big" id="active">Dang tai...</div>
<div style="margin:6px 0 10px"><span id="mode"></span> <span id="runstate"></span></div>
<div class="grid" id="status"></div>
<h2 style="margin-top:14px">Che do</h2>
<div class="row">
<button class="bigbtn modebtn" id="btn-vpn" onclick="setMode('vpn')">🛡 Dung VPN Gate</button>
<button class="bigbtn modebtn" id="btn-v2ray" onclick="setMode('v2ray')">🚀 Dung V2Ray</button>
<button class="bigbtn modebtn" id="btn-direct" onclick="setMode('direct')">⏹ Di thang IP VPS</button>
</div>
<div class="row" style="margin-top:10px">
<button class="bigbtn green" onclick="randomServer()">🎲 Doi ngau nhien (VPN Gate)</button>
<button class="bigbtn sec" onclick="refreshList()">🔄 Lam moi danh sach VPN Gate</button>
<button class="bigbtn sec" onclick="notifyNow()">📨 Gui bao cao Telegram ngay</button>
</div></div>

<div class="card"><h2>1. Server VPN Gate</h2>
<div class="searchrow">
<input id="q" placeholder="Tim theo quoc gia / IP / ten server..." oninput="renderServers()">
<select id="country" onchange="renderServers()"><option value="">Tat ca quoc gia</option></select>
</div>
<small id="count"></small>
<table><thead><tr><th>Quoc gia</th><th>IP</th><th>Ping</th><th>Toc do</th><th>Phien</th><th></th></tr></thead>
<tbody id="servers"></tbody></table></div>

<div class="card"><h2>2. Server V2Ray</h2>
<table><thead><tr><th>Ten</th><th>Loai</th><th>Dia chi</th><th>Trang thai</th><th></th></tr></thead>
<tbody id="v2servers"></tbody></table>
<h2 style="margin-top:14px">Them server V2Ray</h2>
<small>Dan link vmess://, vless://, trojan:// hoac ss:// (lay tu nha cung cap / sub).
Dung gui link qua chat, dan thang vao day.</small>
<input id="link" placeholder="vless://uuid@host:443?security=tls&type=ws#Ten server">
<input id="sname" placeholder="Ten hien thi (de trong thi lay theo link)">
<div class="row"><button onclick="addServer()">Them server V2Ray</button></div>
<h2 style="margin-top:14px">Subscription V2Ray</h2>
<input id="suburl" placeholder="https://sub.example.com/xxxx (de trong = dung SUB_URL trong .env)">
<div class="row"><button class="sec" onclick="subUpdate()">Cap nhat tu subscription</button></div>
</div>

<div class="card"><h2>3. Server rieng (.ovpn)</h2>
<small>Dan nguyen noi dung file .ovpn cua ban vao day (ke ca file cua nha cung cap OpenVPN khac).
Dung gui file .ovpn chua mat khau qua chat, dan thang vao web nay.</small>
<textarea id="ovpn" placeholder="client&#10;dev tun&#10;proto udp&#10;remote may-chu-cua-ban 1194&#10;..."></textarea>
<input id="ovpnname" placeholder="Ten hien thi (vd: Server rieng 1)">
<div class="row"><button class="green" onclick="addOvpn()">➕ Them .ovpn</button></div>
</div>

<div class="card"><h2>Nhat ky</h2><div id="msg">Dang tai...</div></div>

<script>
let lastStatus = null;
async function api(path, body){
  const r = await fetch(path, {method: body ? 'POST' : 'GET',
    headers: {'Content-Type':'application/json'},
    body: body ? JSON.stringify(body) : undefined});
  if(r.status===401) throw new Error('Chưa đăng nhập (401) - tải lại trang và đăng nhập admin/mật khẩu web');
  if(!r.ok){const t=await r.text(); throw new Error('Lỗi HTTP '+r.status+(t?': '+t.slice(0,200):''))}
  return r.json();
}
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function say(t){document.getElementById('msg').textContent = t}
function fmtSpeed(bps){
  if(bps==null) return '?';
  const mb = bps/1000000;
  if(mb>=1) return mb.toFixed(1)+' Mbps';
  return Math.round(bps/1000)+' Kbps';
}
function box(k,v){return '<div class="box"><div class="k">'+k+'</div><div class="v">'+v+'</div></div>'}
async function load(){
  try{
    const st = await api('/api/status');
    if(st.error){say('Loi: '+st.error); return}
    lastStatus = st;
    const t = st.traffic || {};
    document.getElementById('active').textContent = st.active_name || '--';
    const modeBadge = st.mode==='direct'
      ? '<span class="badge direct">Direct - IP VPS</span>'
      : st.mode==='v2ray'
        ? '<span class="badge v2ray">Dang qua V2Ray</span>'
        : '<span class="badge">Dang qua VPN Gate</span>';
    document.getElementById('mode').innerHTML = modeBadge;
    document.getElementById('runstate').innerHTML =
      (st.vpn_running?'<span class="badge">VPN: chay</span>':'<span class="badge off">VPN: dung</span>')+' '+
      (st.v2ray_running?'<span class="badge v2ray">V2Ray: chay</span>':'<span class="badge off">V2Ray: dung</span>')+' '+
      (st.proxy_running?'<span class="badge">3proxy: chay</span>':'<span class="badge off">3proxy: dung</span>');
    document.getElementById('status').innerHTML =
      box('Che do', esc(st.mode_label||st.mode)) +
      box('IP VPS (truc tiep)', esc(st.ip_direct||'?')) +
      box('IP ra ngoai', esc(st.ip_exit||'?')) +
      box('Luu luong 10p qua', esc(t.last10m||'?')) +
      box('Luu luong hom nay', esc(t.today||'?')) +
      box('Tong cong', esc(t.total||'?')) +
      box('Bao cao Telegram', 'moi '+Math.round((st.notify_interval||600)/60)+' phut');
    for(const m of ['vpn','v2ray','direct'])
      document.getElementById('btn-'+m).classList.toggle('on', st.mode===m);
    const sel = document.getElementById('country');
    const cur = sel.value;
    sel.innerHTML = '<option value="">Tat ca quoc gia</option>' +
      (st.countries||[]).map(c=>'<option value="'+esc(c)+'">'+esc(c)+'</option>').join('');
    sel.value = cur;
    renderServers();
    renderV2();
  }catch(e){say('Khong noi duoc web: '+e); document.getElementById('active').textContent = 'Lỗi tải trạng thái: '+e.message}
}
function renderServers(){
  if(!lastStatus) return;
  const q = (document.getElementById('q').value||'').toLowerCase();
  const c = document.getElementById('country').value;
  const all = (lastStatus.servers||[]).filter(s=>s.type==='vpngate'||s.type==='custom-ovpn'||s.type==='custom');
  const list = all.filter(s=>{
    if(c && s.country_long!==c) return false;
    if(!q) return true;
    return ((s.country_long||'')+' '+(s.ip||'')+' '+(s.name||'')+' '+(s.hostname||'')).toLowerCase().includes(q);
  });
  document.getElementById('count').textContent = 'Dang hien '+list.length+' / '+all.length+' server.'+
    (lastStatus.last_list_at ? ' Danh sach VPN Gate cap nhat luc '+lastStatus.last_list_at+'.' : '');
  document.getElementById('servers').innerHTML = list.map(s =>
    '<tr class="'+(s.id===lastStatus.active_id?'active':'')+'"><td>'+esc(s.country_long||s.name||'')+
    '</td><td>'+esc(s.ip||s.address||'')+'</td><td>'+(s.ping!=null?s.ping+' ms':'?')+
    '</td><td>'+fmtSpeed(s.speed)+'</td><td>'+(s.sessions!=null?s.sessions:'?')+
    '</td><td><div class="row">'+
    (s.id===lastStatus.active_id?'Dang dung':'<button onclick="sw(\''+s.id+'\')">Doi sang</button>')+
    '<button class="sec" onclick="test(\''+s.id+'\')">Test</button>'+
    '<button class="danger" onclick="del(\''+s.id+'\')">Xoa</button></div></td></tr>').join('')
    || '<tr><td colspan="6">Chua co server nao - bam "Lam moi danh sach VPN Gate".</td></tr>';
}
function renderV2(){
  if(!lastStatus) return;
  const list = (lastStatus.servers||[]).filter(s=>s.type==='v2ray');
  document.getElementById('v2servers').innerHTML = list.map(s =>
    '<tr class="'+(s.id===lastStatus.active_id?'active':'')+'"><td>'+esc(s.name)+'</td><td>'+esc(s.protocol||'')+
    '</td><td>'+esc(s.address)+':'+esc(s.port)+'</td><td>'+(s.id===lastStatus.active_id?'Dang dung':'')+
    (s.latency_ms!=null?' ('+s.latency_ms+'ms)':'')+'</td><td><div class="row">'+
    (s.id===lastStatus.active_id?'':'<button onclick="sw(\''+s.id+'\')">Doi sang</button>')+
    '<button class="sec" onclick="test(\''+s.id+'\')">Test</button>'+
    '<button class="danger" onclick="del(\''+s.id+'\')">Xoa</button></div></td></tr>').join('')
    || '<tr><td colspan="5">Chua co server V2Ray nao - dan link o muc Them server V2Ray.</td></tr>';
}
async function sw(id){try{say('Dang doi server (OpenVPN can toi 30s)...'); const r=await api('/api/switch',{id}); say(r.message||r.error||JSON.stringify(r)); load()}catch(e){say('Lỗi: '+e.message)}}
async function del(id){if(!confirm('Xoa server nay?'))return; try{const r=await api('/api/delete',{id}); say(r.message||r.error||''); load()}catch(e){say('Lỗi: '+e.message)}}
async function test(id){try{say('Dang test ket noi...'); const r=await api('/api/test',{id}); say(r.message||r.error||JSON.stringify(r)); load()}catch(e){say('Lỗi: '+e.message)}}
async function addServer(){
  const link=document.getElementById('link').value.trim();
  const name=document.getElementById('sname').value.trim();
  if(!link){say('Chua dan link V2Ray.'); return}
  try{say('Dang them...'); const r=await api('/api/add',{link,name});
  say(r.message||r.error||''); document.getElementById('link').value=''; load()}catch(e){say('Lỗi: '+e.message)}}
async function subUpdate(){
  try{say('Dang tai subscription...'); const r=await api('/api/sub-update',{url:document.getElementById('suburl').value.trim()});
  say(r.message||r.error||''); load()}catch(e){say('Lỗi: '+e.message)}}
async function addOvpn(){
  const text=document.getElementById('ovpn').value.trim();
  const name=document.getElementById('ovpnname').value.trim();
  if(!text){say('Chua dan noi dung file .ovpn.'); return}
  try{say('Dang them...'); const r=await api('/api/add-ovpn',{text,name});
  say(r.message||r.error||''); document.getElementById('ovpn').value=''; load()}catch(e){say('Lỗi: '+e.message)}}
async function refreshList(){try{say('Dang tai danh sach VPN Gate...'); const r=await api('/api/refresh-list',{}); say(r.message||r.error||''); load()}catch(e){say('Lỗi: '+e.message)}}
async function randomServer(){try{say('Dang chon ngau nhien server tot...'); const r=await api('/api/random',{}); say(r.message||r.error||''); load()}catch(e){say('Lỗi: '+e.message)}}
async function setMode(m){try{say('Dang doi che do...'); const r=await api('/api/mode',{mode:m}); say(r.message||r.error||''); load()}catch(e){say('Lỗi: '+e.message)}}
async function notifyNow(){try{say('Dang gui bao cao...'); const r=await api('/api/notify-now',{}); say(r.message||r.error||''); load()}catch(e){say('Lỗi: '+e.message)}}
load(); setInterval(load, 10000);
</script></body></html>
"""


class _Handler(BaseHTTPRequestHandler):
    manager = None  # gan tu serve_web
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # giu log gon, khong spam
        pass

    def _auth_ok(self):
        pw = getattr(self.manager, "web_password", "") if self.manager else ""
        if not pw:
            return True
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Basic "):
            return False
        try:
            user, _, pwd = base64.b64decode(auth[6:]).decode("utf-8", "ignore").partition(":")
        except Exception:
            return False
        return user == "admin" and pwd == pw

    def _send(self, body, code=200, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        # Dong ket noi sau moi response: tranh kẹt keep-alive khi di qua
        # cloudflared / proxy (HTTP/1.1 mac dinh giu ket noi).
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, obj, code=200):
        self._send(json.dumps(obj, ensure_ascii=False), code)

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n > 0 else b"{}"
            return json.loads(raw.decode("utf-8", "ignore") or "{}")
        except Exception:
            return {}

    def do_GET(self):
        if not self._auth_ok():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="3proxy-vpn-gate"')
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        if self.path in ("/", "/index.html"):
            self._send(PAGE, 200, "text/html")
        elif self.path == "/api/status":
            try:
                self._send_json(self.manager.get_status())
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
        else:
            self._send_json({"error": "khong co duong dan nay"}, 404)

    def do_POST(self):
        if not self._auth_ok():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="3proxy-vpn-gate"')
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        body = self._read_json()
        m = self.manager
        try:
            if self.path == "/api/add":
                ok, msg = m.add_v2ray_server(body.get("link", ""), body.get("name", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/add-ovpn":
                ok, msg = m.add_ovpn(body.get("text", ""), body.get("name", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/switch":
                ok, msg = m.switch_server(body.get("id", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/delete":
                ok, msg = m.delete_server(body.get("id", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/test":
                self._send_json(m.test_server(body.get("id", "")))
            elif self.path == "/api/mode":
                ok, msg = m.set_mode(body.get("mode", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/sub-update":
                ok, msg = m.update_from_sub(body.get("url") or None)
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/refresh-list":
                ok, msg = m.refresh_list()
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/random":
                ok, msg = m.random_server(body.get("country") or None)
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/notify-now":
                ok, msg = m.notify_now()
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            else:
                self._send_json({"error": "khong co duong dan nay"}, 404)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 500)


def serve_web(manager, port):
    _Handler.manager = manager
    srv = ThreadingHTTPServer(("0.0.0.0", int(port)), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
