# 3proxy + VPN Gate (OpenVPN) trong 1 Docker — đổi IP ra ngoài, web đổi server, bot báo lưu lượng 10 phút/lần

```
Người dùng --(3128 HTTP / 1080 SOCKS5)--> 3proxy --> OpenVPN (tun0, VPN Gate) --> Internet bằng IP của server VPN Gate đang chọn
```

Một container duy nhất chạy cả 3 thứ: **3proxy**, **OpenVPN (VPN Gate, miễn phí)**, **web quản lý + bot Telegram**.
Đổi server trên web là IP ra ngoài đổi theo ngay, không cần mua VPN, không cần sửa file hay restart tay.

## Nó làm gì

- **3proxy**: HTTP proxy cổng `3128`, SOCKS5 cổng `1080`, đăng nhập bằng `PROXY_LOGIN` / `PROXY_PASSWORD` (mặc định user `duyoka`, như gói 3proxy trước của bạn).
- **OpenVPN tới VPN Gate** (vpngate.net): app tự tải danh sách server miễn phí từ API `https://www.vpngate.net/api/iphone/`, giải mã file `.ovpn` (base64) của từng server, chạy OpenVPN với tài khoản mặc định của VPN Gate là `vpn` / `vpn`. Config `.ovpn` của VPN Gate đã có `redirect-gateway` nên toàn bộ lưu lượng trong container đi ra bằng IP server VPN Gate. Tắt VPN (chế độ Direct) thì proxy đi bằng IP VPS gốc.
- **Web đổi server** ở cổng `8080`: thẻ trạng thái to (server đang chạy + quốc gia, IP VPS, IP ra ngoài, lưu lượng), nút lớn **Đổi ngẫu nhiên**, **Đổi server khác cùng nước**, **Làm mới danh sách VPN Gate**, **Dùng Direct**, tìm kiếm + lọc theo quốc gia, bảng server có Ping / Tốc độ / Số phiên, nút **Đổi sang / Test / Xóa**. Thêm server riêng bằng cách dán nội dung file `.ovpn` của bạn.
- **Bot Telegram báo lưu lượng mỗi 10 phút** (`NOTIFY_INTERVAL=600`): upload / download 10 phút qua, tổng hôm nay, tổng cộng, kèm tên server VPN Gate + quốc gia + IP ra ngoài hiện tại. Đổi server trên web thì bot cũng nhắn 1 tin báo IP mới.

## 1. Chuẩn bị

Không cần mua VPN, không cần tài khoản VPN Gate — server VPN Gate là miễn phí, tài khoản mặc định `vpn` / `vpn` đã ghi sẵn trong app.

Trên máy chạy Docker (VPS / PC Linux):

```bash
# Giai nen goi tar.gz hoac git clone repo nay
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

**Lưu ý về `/dev/net/tun`:** OpenVPN cần thiết bị tun trong container. Hầu hết VPS KVM đều có sẵn. VPS OpenVZ / LXC có thể không cho tạo tun — lúc đó OpenVPN báo lỗi, container vẫn chạy 3proxy bằng IP VPS (xem log `docker compose logs -f`, dòng `OpenVPN qua 30s van chua thay tun0`). Kiểm tra nhanh trên VPS: `ls /dev/net/tun` — có file là được.

## 2. Chạy

```bash
# Nếu trước đó có container 3proxy cũ chiếm cổng 3128/1080 thì xóa trước:
docker rm -f 3proxy
docker rm -f 3proxy-v2ray

docker compose up -d --build
docker compose logs -f
```

Chạy xong sẽ thấy `Da san sang: 3proxy 3128/1080 -> OpenVPN (VPN Gate) -> IP server.` và Telegram nhận tin `✅ 3proxy + VPN Gate da khoi dong` (nếu đã đặt token).

```bash
# Kiểm tra
docker ps | grep 3proxy-vpn-gate
curl -s http://127.0.0.1:8080/api/status   # (chưa đặt WEB_PASSWORD mới xem được không cần auth)
```

## 3. Dùng web đổi server

Mở `http://<IP-VPS>:8080`, đăng nhập `admin` / `WEB_PASSWORD`:

1. **Lần đầu**: app tự tải danh sách VPN Gate lúc khởi động. Nếu danh sách trống (lỗi mạng lúc khởi động), bấm **🔄 Làm mới danh sách VPN Gate**.
2. **Đổi server**: bấm **Đổi sang** ở server muốn dùng (nên chọn server ping thấp, tốc độ cao, ít phiên). App ghi file `.ovpn`, chạy OpenVPN, đợi tối đa 30 giây cho `tun0` lên, restart 3proxy, rồi kiểm tra IP ra ngoài qua proxy và báo lên Telegram. Nếu quá 30 giây không lên thì tự về lại server cũ.
3. **Đổi nhanh**: nút **🎲 Đổi ngẫu nhiên** chọn ngẫu nhiên 1 server tốt (ưu tiên ping dưới 100ms, tốc độ cao, ít phiên). Nút **🔁 Đổi server khác cùng nước** đổi sang server khác ở đúng quốc gia đang dùng.
4. **Tìm server**: gõ vào ô tìm kiếm (quốc gia / IP / tên) hoặc chọn quốc gia ở dropdown để lọc bảng.
5. **Test**: nút **Test** chỉ kiểm tra kết nối TCP tới server (mở cổng không), không chứng minh OpenVPN chạy đúng — muốn chắc thì đổi sang rồi xem **IP ra ngoài** có đổi không.
6. **Server riêng**: dán nguyên nội dung file `.ovpn` của bạn (kể cả file của nhà cung cấp OpenVPN khác) vào ô **Thêm server riêng**, đặt tên, bấm **➕ Thêm .ovpn**. Server đầu tiên thêm vào sẽ tự thành server đang chạy.
7. **Đi thẳng**: nút **⏹ Dùng VPN (Direct, IP VPS)** để tắt OpenVPN, proxy đi bằng IP VPS gốc. Bấm **Đổi sang** 1 server để bật VPN trở lại.
8. **Gửi báo cáo ngay**: nút **📨 Gửi báo cáo Telegram ngay** để test bot, khỏi chờ 10 phút.

## 4. Dùng proxy

```
HTTP Proxy:  <IP-VPS>:3128   (user duyoka / mật khẩu trong .env)
SOCKS5:      <IP-VPS>:1080   (cùng tài khoản)
```

Test IP ra ngoài có đúng IP server VPN Gate không:

```bash
curl -x http://duyoka:'MAT-KHAU'@127.0.0.1:3128 https://api.ipify.org
curl -s http://<IP-VPS>:8080/api/status | python3 -m json.tool   # xem ip_exit
```

## 5. Tin nhắn Telegram mẫu (mỗi 10 phút)

```
📊 Luu luong 3proxy - 10 phut qua

🖥 Server VPN Gate: Japan - public-vpn-xxx.opengw.net
🌐 IP ra ngoai: 203.0.113.10
🌐 IP VPS: 103.x.x.x

⬆️ Upload 10p qua: 12.40 MB
⬇️ Download 10p qua: 148.20 MB
📦 Tong 10p qua: 160.60 MB
📅 Hom nay: 1.20 GB
📊 Tong cong: 3.40 GB

🔌 HTTP: 3128 | 🧦 SOCKS5: 1080 | 👤 duyoka
🕒 17:50 09/12/2026
```

Lưu lượng đếm từ **log 3proxy** (2 số cuối mỗi dòng log là byte vào/ra). Nếu log không đọc được thì tự đổi sang đếm qua interface mạng của container — vẫn là lưu lượng thật chạy qua, chỉ không tách riêng từng user được. Số liệu lưu trong `data/traffic.json` nên restart container không mất.

## 6. Dữ liệu lưu ở đâu

Thư mục `data/` (mount vào container):

```
data/
  servers.json     # danh sách server (VPN Gate + server riêng, do web ghi)
  state.json       # server đang chạy + chế độ vpn/direct + giờ làm mới list
  traffic.json     # số liệu lưu lượng tích lũy
  3proxy.conf      # config 3proxy tự sinh (đừng sửa tay, web ghi đè)
  vpn/
    auth.txt       # tài khoản VPN Gate mặc định: vpn / vpn
    <id>.ovpn      # file .ovpn của từng server (giải mã từ API / do bạn dán)
    last_list.json # danh sách VPN Gate tải về lần cuối (để đổi server khi mất mạng)
  logs/
    3proxy.log     # log 3proxy, dùng để đếm lưu lượng
    openvpn.log    # log OpenVPN, xem khi VPN không lên
```

Muốn chép sẵn server từ trước: copy `servers.example.json` thành `data/servers.json` rồi **thay toàn bộ bằng server thật** (file mẫu chỉ là ví dụ giả, hostname/IP trong đó không chạy được), sau đó `docker compose up -d`.

## 7. Lỗi hay gặp

- `port is already allocated` / container trùng tên → container `3proxy` hoặc `3proxy-v2ray` cũ còn chạy: `docker rm -f 3proxy 3proxy-v2ray` rồi chạy lại.
- `Cannot open /dev/net/tun` / `OpenVPN qua 30s van chua thay tun0` → VPS không cho tạo tun (thường là OpenVZ/LXC). Kiểm tra `ls /dev/net/tun` trên VPS, hỏi nhà cung cấp bật TUN/TAP, hoặc đổi sang VPS KVM. Tạm thời proxy vẫn chạy bằng IP VPS.
- Đổi server báo lỗi, IP ra ngoài không đổi → server VPN Gate đó chết / quá tải (server miễn phí, nhiều người dùng chung). Bấm **🎲 Đổi ngẫu nhiên** hoặc chọn server khác có ping thấp, xem log OpenVPN: `docker compose logs -f` và `data/logs/openvpn.log`.
- VPN Gate chậm / tải danh sách lỗi → `vpngate.net` có lúc chậm hoặc chặn. Bấm **Làm mới danh sách** lại sau vài phút; danh sách cũ vẫn còn trong `data/vpn/last_list.json` nên vẫn đổi được server cũ.
- OpenVPN timeout 30s → server chậm bắt tay. Thử server khác, ưu tiên server ping dưới 100ms.
- Không nhận tin Telegram → kiểm tra đã `/start` với bot chưa, `CHAT_ID` đúng chưa; bấm **Gửi báo cáo Telegram ngay** trên web để test; xem log container.
- Đổi server xong proxy chậm vài giây → bình thường, OpenVPN đang bắt tay lại với server mới.

## 8. Bảo mật

- File `.env` chứa mật khẩu + token, **đừng up lên GitHub, đừng gửi qua chat**. Đã có `.gitignore` chặn sẵn.
- File `.ovpn` riêng có thể chứa mật khẩu/chứng chỉ của bạn — chỉ dán vào web, **đừng gửi qua chat hay Telegram**.
- Đặt `WEB_PASSWORD` vì web mở cổng 8080. Không đặt thì ai cũng mở được web và đổi server của bạn.
- **VPN Gate là VPN miễn phí công cộng**: tốc độ không ổn định, IP có thể bị nhiều người dùng chung, server có thể biến mất bất cứ lúc nào. Không dùng cho tài khoản quan trọng, ngân hàng, hay dữ liệu nhạy cảm. Chỉ dùng để đổi IP lướt web / chạy proxy thông thường.
- Muốn đổi mật khẩu proxy: sửa `PROXY_PASSWORD` trong `.env` rồi `docker compose up -d --build` (3proxy đọc lại config lúc restart).
- Dừng hẳn: `docker compose down`
