# 3proxy + VPN Gate + V2Ray trong 1 Docker — đổi IP ra ngoài, web đổi chế độ/server, bot báo lưu lượng 10 phút/lần

```
Người dùng --(3128 HTTP / 1080 SOCKS5)--> 3proxy --> VPN Gate (OpenVPN, tun0)
                                                    / V2Ray (socks 127.0.0.1:10808)
                                                    / Direct (IP VPS)
```

Một container duy nhất chạy cả 4 thứ: **3proxy**, **OpenVPN (VPN Gate, miễn phí)**, **V2Ray**, **web quản lý + bot Telegram**.
Chọn chế độ nào trên web là IP ra ngoài đổi theo chế độ đó, không cần sửa file hay restart tay.

## Nó làm gì

- **3proxy**: HTTP proxy cổng `3128`, SOCKS5 cổng `1080`, đăng nhập bằng `PROXY_LOGIN` / `PROXY_PASSWORD` (mặc định user `duyoka`, như các gói 3proxy trước của bạn).
- **3 chế độ, chỉ 1 chế độ chạy tại 1 thời điểm** (đổi chế độ là tự dừng cái cũ, bật cái mới, restart 3proxy):
  - **VPN Gate** (miễn phí, không cần mua VPN hay tài khoản): app tự tải danh sách server từ API `https://www.vpngate.net/api/iphone/`, giải mã file `.ovpn` (base64), chạy OpenVPN với tài khoản mặc định `vpn` / `vpn`. Config `.ovpn` đã có `redirect-gateway` nên toàn bộ lưu lượng đi ra bằng IP server VPN Gate.
  - **V2Ray**: client trong container, nhận lưu lượng từ 3proxy qua SOCKS nội bộ `127.0.0.1:10808`, đi ra bằng IP server V2Ray đang chọn. Hỗ trợ link `vmess://`, `vless://`, `trojan://`, `ss://` (kể cả VLESS TLS/Reality, WS/gRPC/TCP). Khi bật V2Ray thì OpenVPN dừng hẳn trước để tránh double-hop gây nhầm IP.
  - **Direct**: cả OpenVPN và V2Ray đều dừng, proxy đi bằng IP VPS gốc.
- **Web đổi chế độ/server** ở cổng `8080`: thẻ trạng thái to (chế độ + server + quốc gia, IP VPS, IP ra ngoài, lưu lượng), 3 nút chế độ lớn **Dùng VPN Gate / Dùng V2Ray / Đi thẳng IP VPS**, nút **Đổi ngẫu nhiên** (VPN Gate), **Làm mới danh sách VPN Gate**, tìm kiếm + lọc theo quốc gia, bảng server VPN Gate có Ping / Tốc độ / Số phiên, bảng server V2Ray, thêm server V2Ray bằng link hoặc subscription, thêm server riêng bằng cách dán nội dung file `.ovpn`.
- **Bot Telegram báo lưu lượng mỗi 10 phút** (`NOTIFY_INTERVAL=600`): upload / download 10 phút qua, tổng hôm nay, tổng cộng, kèm chế độ + tên server + quốc gia + IP ra ngoài hiện tại. Đổi chế độ/server trên web thì bot cũng nhắn 1 tin báo IP mới.

## 1. Chuẩn bị

- Chế độ VPN Gate: không cần mua gì, server miễn phí, tài khoản mặc định `vpn` / `vpn` đã ghi sẵn trong app.
- Chế độ V2Ray: cần có sẵn 1 server V2Ray (VMess / VLESS / Trojan / Shadowsocks) — link của nhà cung cấp hoặc tự dựng. **Đừng gửi link server qua chat**, dán thẳng vào web sau khi chạy.

Trên máy chạy Docker (VPS / PC Linux):

```bash
git clone https://github.com/duyola2k3/3proxy-vpn-gate.git   # hoặc giải nén gói tar.gz
cd 3proxy-vpn-gate
cp .env.example .env
nano .env
```

Điền trong `.env`:

| Biến | Bắt buộc | Ghi chú |
|---|---|---|
| `PROXY_PASSWORD` | có | Mật khẩu proxy 3128/1080 |
| `BOT_TOKEN` | không | Token bot ở `@BotFather` (để trống thì chỉ ghi log, không gửi Telegram) |
| `CHAT_ID` | không | ID chat, lấy ở `@userinfobot` (nhóm thì số âm) |
| `WEB_PASSWORD` | nên đặt | Mật khẩu web, user đăng nhập là `admin` |
| `WEB_PORT` | không | Mặc định `8080` |
| `NOTIFY_INTERVAL` | không | Mặc định `600` giây = 10 phút |
| `VPNGATE_API_URL` | không | Mặc định `https://www.vpngate.net/api/iphone/` |
| `SUB_URL` | không | Link subscription V2Ray, tự tải lúc khởi động |

**Lưu ý về `/dev/net/tun`:** OpenVPN cần thiết bị tun trong container. Hầu hết VPS KVM đều có sẵn. VPS OpenVZ / LXC có thể không cho tạo tun — lúc đó chế độ VPN Gate không chạy được (chế độ V2Ray và Direct vẫn chạy bình thường). Kiểm tra nhanh trên VPS: `ls /dev/net/tun` — có file là được.

## 2. Chạy

```bash
# Nếu trước đó có container 3proxy cũ chiếm cổng 3128/1080 thì xóa trước:
docker rm -f 3proxy
docker rm -f 3proxy-v2ray

docker compose up -d --build
docker compose logs -f
```

Chạy xong sẽ thấy `Da san sang: 3proxy 3128/1080 -> VPN Gate / V2Ray / Direct.` và Telegram nhận tin `✅ 3proxy + VPN Gate + V2Ray da khoi dong` (nếu đã đặt token).

```bash
# Kiểm tra
docker ps | grep 3proxy-vpn-gate
curl -s http://127.0.0.1:8080/api/status   # (chưa đặt WEB_PASSWORD mới xem được không cần auth)
```

**Nâng cấp từ v1.0:** `servers.json` và `state.json` cũ trong `data/` vẫn dùng được — server VPN Gate cũ load lên vẫn là loại `vpngate`, chế độ cũ `vpn` giữ nguyên. `servers.json` của gói 3proxy-v2ray cũ (server có `protocol`) nếu chép sang cũng load được thành loại `v2ray`.

## 3. Dùng web đổi chế độ / server

Mở `http://<IP-VPS>:8080`, đăng nhập `admin` / `WEB_PASSWORD`:

1. **Đổi chế độ**: bấm 1 trong 3 nút **Dùng VPN Gate / Dùng V2Ray / Đi thẳng IP VPS**. Nút của chế độ đang chạy được tô xanh. Bấm **Dùng V2Ray** khi chưa có server V2Ray nào thì web báo lỗi, phải thêm server trước.
2. **VPN Gate**: lần đầu app tự tải danh sách lúc khởi động. Nếu danh sách trống, bấm **🔄 Làm mới danh sách VPN Gate**. Bấm **Đổi sang** ở server muốn dùng (nên chọn ping thấp, tốc độ cao, ít phiên) — app ghi file `.ovpn`, chạy OpenVPN, đợi tối đa 30 giây cho `tun0` lên, restart 3proxy, kiểm tra IP ra ngoài và báo Telegram. Quá 30 giây không lên thì tự về lại server cũ.
3. **Đổi nhanh**: nút **🎲 Đổi ngẫu nhiên** chọn ngẫu nhiên 1 server VPN Gate tốt (ưu tiên ping dưới 100ms, tốc độ cao, ít phiên).
4. **V2Ray**: dán link `vless://...` / `vmess://...` / `trojan://...` / `ss://...` vào ô, bấm **Thêm server V2Ray**, rồi bấm **Đổi sang**. Hoặc dán link subscription vào ô rồi bấm **Cập nhật từ subscription** (hoặc đặt `SUB_URL` trong `.env` để tự tải lúc khởi động).
5. **Server riêng (.ovpn)**: dán nguyên nội dung file `.ovpn` của bạn vào mục 3, bấm **➕ Thêm .ovpn** — server này chạy bằng OpenVPN, cùng chế độ VPN Gate.
6. **Test**: nút **Test** chỉ kiểm tra kết nối TCP tới server (mở cổng không), không chứng minh VPN/V2Ray chạy đúng — muốn chắc thì đổi sang rồi xem **IP ra ngoài** có đổi không.
7. **Gửi báo cáo ngay**: nút **📨 Gửi báo cáo Telegram ngay** để test bot, khỏi chờ 10 phút.

## 4. Dùng proxy

```
HTTP Proxy:  <IP-VPS>:3128   (user duyoka / mật khẩu trong .env)
SOCKS5:      <IP-VPS>:1080   (cùng tài khoản)
```

Test IP ra ngoài có đúng IP server đang chọn không:

```bash
curl -x http://duyoka:'MAT-KHAU'@127.0.0.1:3128 https://api.ipify.org
curl -s http://<IP-VPS>:8080/api/status | python3 -m json.tool   # xem ip_exit, mode
```

## 5. Tin nhắn Telegram mẫu (mỗi 10 phút)

```
📊 Luu luong 3proxy - 10 phut qua

🔀 Che do: VPN Gate
🖥 Server: public-vpn-xxx.opengw.net (Japan)
🌐 IP ra ngoai: 203.0.113.10
🌐 IP VPS: 103.x.x.x

⬆️ Upload 10p qua: 12.40 MB
⬇️ Download 10p qua: 148.20 MB
📦 Tong 10p qua: 160.60 MB
📅 Hom nay: 1.20 GB
📊 Tong cong: 3.40 GB

🔌 HTTP: 3128 | 🧦 SOCKS5: 1080 | 👤 duyoka
🕒 19:05 09/12/2026
```

Lưu lượng đếm từ **log 3proxy** (2 số cuối mỗi dòng log là byte vào/ra). Nếu log không đọc được thì tự đổi sang đếm qua interface mạng của container — vẫn là lưu lượng thật chạy qua, chỉ không tách riêng từng user được. Số liệu lưu trong `data/traffic.json` nên restart container không mất.

## 6. Dữ liệu lưu ở đâu

Thư mục `data/` (mount vào container):

```
data/
  servers.json     # danh sách server (VPN Gate + V2Ray + .ovpn riêng, do web ghi)
  state.json       # server đang chạy + chế độ vpn/v2ray/direct
  traffic.json     # số liệu lưu lượng tích lũy
  3proxy.conf      # config 3proxy tự sinh (đừng sửa tay, web ghi đè)
  vpn/
    auth.txt       # tài khoản VPN Gate mặc định: vpn / vpn
    <id>.ovpn      # file .ovpn của từng server (giải mã từ API / do bạn dán)
    last_list.json # danh sách VPN Gate tải về lần cuối
  v2ray/
    config.json    # config V2Ray tự sinh theo server đang chọn
  logs/
    3proxy.log     # log 3proxy, dùng để đếm lưu lượng
    openvpn.log    # log OpenVPN, xem khi VPN không lên
    v2ray-access.log / v2ray-error.log
```

Muốn chép sẵn server từ trước: copy `servers.example.json` thành `data/servers.json` rồi **thay toàn bộ bằng server thật** (file mẫu chỉ là ví dụ giả, hostname/IP trong đó không chạy được), sau đó `docker compose up -d`.

## 7. Lỗi hay gặp

- `port is already allocated` / container trùng tên → container `3proxy` hoặc `3proxy-v2ray` cũ còn chạy: `docker rm -f 3proxy 3proxy-v2ray` rồi chạy lại.
- `Cannot open /dev/net/tun` / `OpenVPN qua 30s van chua thay tun0` → VPS không cho tạo tun (thường là OpenVZ/LXC). Kiểm tra `ls /dev/net/tun` trên VPS, hỏi nhà cung cấp bật TUN/TAP, hoặc đổi sang VPS KVM. Tạm thời dùng chế độ V2Ray hoặc Direct, proxy vẫn chạy.
- Đổi server VPN Gate báo lỗi, IP ra ngoài không đổi → server đó chết / quá tải (server miễn phí, nhiều người dùng chung). Bấm **🎲 Đổi ngẫu nhiên** hoặc chọn server khác có ping thấp, xem log OpenVPN: `docker compose logs -f` và `data/logs/openvpn.log`.
- VPN Gate chậm / tải danh sách lỗi → `vpngate.net` có lúc chậm hoặc chặn HTTPS. Bấm **Làm mới danh sách** lại sau vài phút; danh sách cũ vẫn còn trong `data/vpn/last_list.json` nên vẫn đổi được server cũ. Nếu VPS chặn HTTPS tới vpngate.net thì đổi `VPNGATE_API_URL` sang `http://` trong `.env`.
- Web đổi sang V2Ray báo lỗi, IP ra ngoài không đổi → link server sai / hết hạn / server chặn. Bấm **Test** xem có nối TCP được không, thử server khác, xem log: `docker compose logs -f` (dòng `Config V2Ray sai` hoặc `V2Ray thoat ngay`).
- `v2ray test` báo lỗi Reality/TLS → kiểm tra `sni`, `pbk`, `fp` trong link; Reality bắt buộc có `pbk`.
- Không nhận tin Telegram → kiểm tra đã `/start` với bot chưa, `CHAT_ID` đúng chưa; bấm **Gửi báo cáo Telegram ngay** trên web để test; xem log container.
- Đổi chế độ/server xong proxy chậm vài giây → bình thường, OpenVPN/V2Ray đang bắt tay lại với server mới.

## 8. Bảo mật

- File `.env` chứa mật khẩu + token, **đừng up lên GitHub, đừng gửi qua chat**. Đã có `.gitignore` chặn sẵn.
- Link V2Ray chứa UUID/mật khẩu, file `.ovpn` riêng có thể chứa mật khẩu/chứng chỉ — chỉ dán vào web, **đừng gửi qua chat hay Telegram**.
- Đặt `WEB_PASSWORD` vì web mở cổng 8080. Không đặt thì ai cũng mở được web và đổi chế độ/server của bạn.
- **VPN Gate là VPN miễn phí công cộng**: tốc độ không ổn định, IP có thể bị nhiều người dùng chung, server có thể biến mất bất cứ lúc nào. Không dùng cho tài khoản quan trọng, ngân hàng, hay dữ liệu nhạy cảm. Chỉ dùng để đổi IP lướt web / chạy proxy thông thường.
- Muốn đổi mật khẩu proxy: sửa `PROXY_PASSWORD` trong `.env` rồi `docker compose up -d --build` (3proxy đọc lại config lúc restart).
- Dừng hẳn: `docker compose down`
