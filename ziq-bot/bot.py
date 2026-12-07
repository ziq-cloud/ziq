"""ZIQFX Telegram gold bot: /mapping [tf] /direction /zones /news /prediction (+ @mention keywords).

Run modes:
  python3 bot.py            # webhook server (Render): listens on $PORT, registers the webhook
                            # at $PUBLIC_URL or $RENDER_EXTERNAL_URL
  python3 bot.py --poll     # long polling (local testing; removes any webhook first)

Environment:
  TELEGRAM_BOT_TOKEN   bot token from @BotFather (required)
  TWELVEDATA_API_KEY   Twelve Data API key (required on the host)
  ALLOWED_CHAT_IDS     comma-separated chat ids allowed to use the bot (empty = every chat)
  WEBHOOK_SECRET       optional; defaults to a value derived from the token
"""
import hashlib
import json
import os
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chart
import market
import news
import replies

def clean_token(raw):
    """Undo phone autocorrect: iOS 'smart punctuation' turns '--' into an em dash when pasting."""
    t = raw.strip().strip("\"'").replace("\u2014", "--").replace("\u2013", "-")
    return "".join(ch for ch in t if ch.isascii() and not ch.isspace())


TOKEN = clean_token(os.environ.get("TELEGRAM_BOT_TOKEN", ""))
API = f"https://api.telegram.org/bot{TOKEN}"
ALLOWED = {x.strip() for x in os.environ.get("ALLOWED_CHAT_IDS", "").split(",") if x.strip()}
SECRET = os.environ.get("WEBHOOK_SECRET") or hashlib.sha256(("ziq" + TOKEN).encode()).hexdigest()[:40]
COOLDOWN = 20  # seconds per chat+command
BOTNAME = ""

KEYWORDS = [
    ("mapping", ("mapping", "maping", "mappinh", "map", "chart", "carta")),
    ("direction", ("direction", "direvtion", "arah", "bias", "buy", "sell", "signal", "trend")),
    ("zones", ("zone", "zon", "support", "resistance", "level", "sr")),
    ("prediction", ("prediction", "predict", "ramalan", "senario", "forecast")),
    ("news", ("news", "berita", "nfp", "cpi", "fomc", "calendar", "kalendar")),
]
_last = {}


# ---------------------------------------------------------------- telegram api

def tg(method, params=None, files=None, timeout=60):
    url = f"{API}/{method}"
    if files:
        boundary = uuid.uuid4().hex
        body = b""
        for k, v in (params or {}).items():
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
        for k, (fname, data) in files.items():
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
                     f"Content-Type: image/png\r\n\r\n").encode() + data + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    else:
        req = urllib.request.Request(url, data=json.dumps(params or {}).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"ok": False, "description": e.read().decode()[:300]}
    except Exception as e:
        return {"ok": False, "description": str(e)}


def send_text(chat, text, reply_to=None):
    for i in range(0, len(text), 3900):
        p = {"chat_id": chat, "text": text[i:i + 3900], "disable_web_page_preview": True}
        if reply_to and i == 0:
            p["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        tg("sendMessage", p)


def send_album(chat, pngs, caption, reply_to=None):
    media = [{"type": "photo", "media": f"attach://p{i}"} for i in range(len(pngs))]
    media[0]["caption"] = caption[:1024]
    params = {"chat_id": chat, "media": json.dumps(media)}
    if reply_to:
        params["reply_parameters"] = json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})
    r = tg("sendMediaGroup", params, files={f"p{i}": (f"p{i}.png", d) for i, d in enumerate(pngs)})
    if not r.get("ok"):
        raise RuntimeError(r.get("description"))


# ---------------------------------------------------------------- commands

def parse(msg):
    """Return the command name for a message, or None if the bot should stay quiet."""
    text = (msg.get("text") or msg.get("caption") or "").strip()
    if not text:
        return None
    low = text.lower()
    if low.startswith("/"):
        head = low.split()[0][1:]
        name, _, target = head.partition("@")
        if target and BOTNAME and target != BOTNAME.lower():
            return None
        aliases = {"start": "help", "help": "help", "mapping": "mapping", "map": "mapping",
                   "direction": "direction", "arah": "direction", "bias": "direction",
                   "zones": "zones", "zone": "zones", "news": "news",
                   "prediction": "prediction", "predict": "prediction", "ramalan": "prediction"}
        return aliases.get(name)
    mentioned = BOTNAME and f"@{BOTNAME.lower()}" in low
    reply_to_bot = (msg.get("reply_to_message", {}).get("from", {}).get("username", "") or "").lower() == BOTNAME.lower() if BOTNAME else False
    if not (mentioned or reply_to_bot):
        return None
    words = low.replace(f"@{BOTNAME.lower()}", " ")
    for cmd, keys in KEYWORDS:
        if any(k in words.split() or (len(k) > 3 and k in words) for k in keys):
            return cmd
    return "help"


TF_WORDS = {"d1": "d1", "daily": "d1", "h4": "h4", "4h": "h4", "h1": "h1", "1h": "h1",
            "m30": "m30", "30m": "m30", "m15": "m15", "15m": "m15", "m5": "m5", "5m": "m5"}


def find_tfs(text):
    """Timeframes named in a message, in canonical order; empty means all six."""
    words = {w.strip(".,!?/").lower() for w in (text or "").split()}
    found = {TF_WORDS[w] for w in words if w in TF_WORDS}
    return [tf for tf in market.ORDER if tf in found]


def run_command(cmd, chat, msg_id, text=""):
    if cmd == "help":
        send_text(chat, replies.help_text(BOTNAME), msg_id)
        return
    if cmd == "news":
        tg("sendChatAction", {"chat_id": chat, "action": "typing"})
        send_text(chat, news.news_text(), msg_id)
        return
    events = None
    if cmd == "prediction":
        tg("sendChatAction", {"chat_id": chat, "action": "typing"})
        try:
            words = [w.strip(".,!?").lower() for w in text.split()]
            events = news.release_events(words)
        except Exception:
            send_text(chat, "Maaf, kalendar ekonomi tak dapat diambil sekarang. Cuba lagi sebentar. 🙏", msg_id)
            return
    tg("sendChatAction", {"chat_id": chat, "action": "upload_photo" if cmd == "mapping" else "typing"})
    try:
        s = market.snapshot()
    except market.DataError:
        send_text(chat, "Maaf, data harga gold tak dapat diambil sekarang. Cuba lagi dalam beberapa minit. 🙏", msg_id)
        return
    if cmd == "prediction":
        if events:
            up, dn, sup_z, res_z = replies.scenario_levels(s)
            png = chart.render_scenario(s["bars"]["h1"], sup_z, res_z, up, dn, replies.prediction_title(events),
                                        f"Harga {s['price']:.2f} • H1 • senario news (naked chart)", n=70)
            tg("sendPhoto", {"chat_id": chat, "caption": "🔮 ZIQFX | NEWS PREDICTION — " + replies.prediction_title(events),
                             "reply_parameters": json.dumps({"message_id": msg_id, "allow_sending_without_reply": True})},
               files={"photo": ("prediction.png", png)})
        send_text(chat, replies.prediction_text(s, events), msg_id)
    elif cmd == "direction":
        send_text(chat, replies.direction_text(s), msg_id)
    elif cmd == "zones":
        send_text(chat, replies.zones_text(s), msg_id)
    elif cmd == "mapping":
        tfs = find_tfs(text) or market.ORDER
        sub = f"Harga {s['price']:.2f} • Bias {s['main']} • {s['focus']}"
        pngs = []
        for tf in tfs:
            sup, res = s["zones"][tf]
            pngs.append(chart.render(s["bars"][tf], sup, res, f"XAUUSD • {market.LABEL[tf]} MAPPING", sub,
                                     n=market.CHART_BARS[tf]))
        try:
            if len(pngs) == 1:
                r = tg("sendPhoto", {"chat_id": chat, "caption": replies.mapping_caption(s, tfs)[:1024],
                                     "reply_parameters": json.dumps({"message_id": msg_id,
                                                                     "allow_sending_without_reply": True})},
                       files={"photo": ("chart.png", pngs[0])})
                if not r.get("ok"):
                    raise RuntimeError(r.get("description"))
            else:
                send_album(chat, pngs, replies.mapping_caption(s, tfs), msg_id)
        except RuntimeError:
            send_text(chat, replies.zones_text(s), msg_id)


def handle_update(upd):
    msg = upd.get("message") or upd.get("channel_post")
    if not msg:
        return
    chat = str(msg["chat"]["id"])
    if ALLOWED and chat not in ALLOWED:
        return
    cmd = parse(msg)
    if not cmd:
        return
    text = msg.get("text") or msg.get("caption") or ""
    key = (chat, cmd, tuple(find_tfs(text)) if cmd == "mapping" else ())
    if time.time() - _last.get(key, 0) < COOLDOWN:
        return
    _last[key] = time.time()
    try:
        run_command(cmd, chat, msg.get("message_id"), text)
    except Exception:
        traceback.print_exc()
        send_text(chat, "Maaf, ada masalah teknikal. Cuba lagi sebentar. 🙏", msg.get("message_id"))


# ---------------------------------------------------------------- server / polling

class Hook(BaseHTTPRequestHandler):
    def _ok(self, body=b"ok"):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/status"):
            self._ok(status_text().encode())
            return
        self._ok(b"ZIQFX gold bot is running")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        if self.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
            self.send_response(403)
            self.end_headers()
            return
        self._ok()
        try:
            upd = json.loads(raw)
        except json.JSONDecodeError:
            return
        threading.Thread(target=handle_update, args=(upd,), daemon=True).start()

    def log_message(self, *a):
        pass


STATUS = {"getMe": "not run", "setWebhook": "not run"}


def status_text():
    """Diagnostics page (no secrets): bot id prefix of the token, getMe and setWebhook results."""
    bot_id = TOKEN.split(":")[0] if ":" in TOKEN else "?"
    shape = "ok" if (":" in TOKEN and len(TOKEN.split(":")[1]) >= 30) else "BAD FORMAT"
    return (f"ZIQFX gold bot status\n"
            f"token bot id: {bot_id} (format {shape}, length {len(TOKEN)})\n"
            f"getMe: {STATUS['getMe']}\n"
            f"setWebhook: {STATUS['setWebhook']}\n"
            f"twelvedata key set: {'yes' if market.TD_KEY and market.TD_KEY != 'proxy-injected' else 'NO'}\n")


def setup_identity():
    global BOTNAME
    me = tg("getMe")
    BOTNAME = me.get("result", {}).get("username", "") if me.get("ok") else ""
    STATUS["getMe"] = f"ok @{BOTNAME}" if me.get("ok") else f"FAILED {me.get('description', '')}"
    tg("setMyCommands", {"commands": [
        {"command": "mapping", "description": "Chart 6 TF (D1–M5) dengan zon; /mapping h4 untuk satu TF"},
        {"command": "direction", "description": "Bias gold sekarang + zon BUY/SELL"},
        {"command": "zones", "description": "Zon support & resistance harian"},
        {"command": "news", "description": "News high impact USD minggu ini"},
        {"command": "prediction", "description": "Senario gold untuk news high impact seterusnya (cth /prediction cpi)"},
        {"command": "help", "description": "Senarai command"},
    ]})
    print(f"bot @{BOTNAME or '?'} ready", flush=True)


def serve():
    port = int(os.environ.get("PORT", "8080"))
    public = (os.environ.get("PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
    setup_identity()
    if public:
        r = tg("setWebhook", {"url": f"{public}/telegram", "secret_token": SECRET,
                              "allowed_updates": ["message"], "drop_pending_updates": False})
        STATUS["setWebhook"] = f"{r.get('ok')} {r.get('description', '')} -> {public}/telegram"
        print("setWebhook:", r.get("ok"), r.get("description", ""), flush=True)
    else:
        print("PUBLIC_URL / RENDER_EXTERNAL_URL not set: webhook not registered", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Hook).serve_forever()


def poll():
    setup_identity()
    tg("deleteWebhook", {"drop_pending_updates": True})
    off = 0
    while True:
        r = tg("getUpdates", {"offset": off, "timeout": 50, "allowed_updates": ["message"]}, timeout=70)
        for u in r.get("result", []) if r.get("ok") else []:
            off = u["update_id"] + 1
            threading.Thread(target=handle_update, args=(u,), daemon=True).start()
        if not r.get("ok"):
            time.sleep(5)


if __name__ == "__main__":
    if not TOKEN:
        sys.exit("TELEGRAM_BOT_TOKEN is not set")
    poll() if "--poll" in sys.argv else serve()
