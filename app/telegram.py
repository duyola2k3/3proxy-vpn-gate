"""Gui tin nhan Telegram (stdlib only)."""
import json
import urllib.error
import urllib.request


def send_message(token, chat_id, text):
    """Tra ve (ok, loi). Khong raise."""
    if not token or not chat_id:
        return False, "thieu BOT_TOKEN hoac CHAT_ID"
    url = "https://api.telegram.org/bot%s/sendMessage" % token
    payload = {"chat_id": chat_id, "text": text,
               "parse_mode": "HTML", "disable_web_page_preview": True}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            body = json.loads(r.read().decode("utf-8", "ignore"))
        if body.get("ok"):
            return True, ""
        return False, str(body)[:200]
    except urllib.error.HTTPError as e:
        try:
            return False, "HTTP %d: %s" % (e.code, e.read().decode("utf-8", "ignore")[:200])
        except Exception:
            return False, "HTTP %d" % e.code
    except Exception as e:
        return False, str(e)[:200]
