# 3proxy + OpenVPN (VPN Gate) + Web doi server + Bot Telegram bao luu luong 10 phut/lan
# Chi dung Python stdlib cho phan web/bot, khong can pip install gi them.
FROM python:3.12-slim-bookworm

ARG THREEPROXY_VERSION=0.9.5
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data

RUN apt-get update && apt-get install -y --no-install-recommends \
    openvpn curl ca-certificates iproute2 procps iputils-ping iptables \
    build-essential \
 && rm -rf /var/lib/apt/lists/*

# 3proxy: build tu source (ban Debian khong co san goi on dinh)
RUN curl -fsSL "https://github.com/3proxy/3proxy/archive/refs/tags/${THREEPROXY_VERSION}.tar.gz" -o /tmp/3proxy.tar.gz \
 && tar -xzf /tmp/3proxy.tar.gz -C /tmp \
 && cd "/tmp/3proxy-${THREEPROXY_VERSION}" && make -f Makefile.Linux \
 && cp bin/3proxy /usr/local/bin/3proxy && chmod +x /usr/local/bin/3proxy \
 && cd / && rm -rf "/tmp/3proxy-${THREEPROXY_VERSION}" /tmp/3proxy.tar.gz

WORKDIR /app
COPY app/ ./app/
COPY tests/ ./tests/
RUN python3 -m py_compile app/*.py tests/*.py
RUN mkdir -p /data/logs /data/vpn

EXPOSE 3128 1080 8080
CMD ["python3", "app/main.py"]
