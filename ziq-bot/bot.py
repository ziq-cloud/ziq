"""ZIQFX Telegram gold bot: /mapping [tf] /direction /zones /news /prediction /price /outlook /session /lot
(+ @mention keywords) and zone-touch alerts to the group.

Run modes:
  python3 bot.py            # webhook server (Render): listens on $PORT, registers the webhook
                            # at $PUBLIC_URL or $RENDER_EXTERNAL_URL
  python3 bot.py --poll     # long polling (local testing; removes any webhook first)

Environment:
  TELEGRAM_BOT_TOKEN   bot token from @BotFather (required)
  TWELVEDATA_API_KEY   Twelve Data API key (required on the host)
  ALLOWED_CHAT_IDS     comma-separated chat ids allowed to use the bot (empty = every chat)
  WEBHOOK_SECRET       optional; defaults to a value derived from the token
  ALERT_CHAT_ID        chat for zone alerts (default: first ALLOWED_CHAT_IDS); ZONE_ALERTS=off disables
  ALERT_EVERY_MIN      minutes between zone checks (default 15; each check costs 1 Twelve Data credit)
  NEWS_ALERTS          on/off: countdown posts before high-impact USD news (default on)
  NEWS_ALERT_LEADS     minutes before the release, comma-separated (default 30,5)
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
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chart
import content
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
    ("price", ("price", "harga")),
    ("outlook", ("outlook",)),
    ("session", ("session", "sesi")),
    ("lot", ("lot",)),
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
                   "prediction": "prediction", "predict": "prediction", "ramalan": "prediction",
                   "price": "price", "harga": "price", "outlook": "outlook", "session": "session",
                   "sesi": "session", "lot": "lot"}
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
    if cmd == "lot":
        send_text(chat, content.lot_reply(text), msg_id)
        return
    if cmd in ("outlook", "session"):
        tg("sendChatAction", {"chat_id": chat, "action": "typing"})
        try:
            send_text(chat, content.outlook_reply() if cmd == "outlook" else content.session_reply(), msg_id)
        except Exception:
            send_text(chat, "Maaf, outlook tak dapat diambil sekarang. Cuba lagi sebentar. 🙏", msg_id)
        return
    if cmd == "price":
        tg("sendChatAction", {"chat_id": chat, "action": "typing"})
        try:
            send_text(chat, content.price_text(market.bars("m5")), msg_id)
        except market.DataError:
            send_text(chat, "Maaf, data harga gold tak dapat diambil sekarang. Cuba lagi dalam beberapa minit. 🙏", msg_id)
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
    first = (msg.get("text") or "").strip().lower().split("@")[0].split()
    if first and first[0] == "/chatid":
        title = msg["chat"].get("title") or "chat ini"
        send_text(chat, f"🆔 Chat id {title}: {chat}\n"
                        f"{'✅ Bot aktif di sini.' if not ALLOWED or chat in ALLOWED else '🔒 Bot belum aktif di sini. Tambah id ini dalam ALLOWED_CHAT_IDS di Render.'}",
                  msg.get("message_id"))
        return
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


STATUS = {"getMe": "not run", "setWebhook": "not run", "alerts": "not run", "news_alerts": "not run"}


def status_text():
    """Diagnostics page (no secrets): bot id prefix of the token, getMe and setWebhook results."""
    bot_id = TOKEN.split(":")[0] if ":" in TOKEN else "?"
    shape = "ok" if (":" in TOKEN and len(TOKEN.split(":")[1]) >= 30) else "BAD FORMAT"
    return (f"ZIQFX gold bot status\n"
            f"token bot id: {bot_id} (format {shape}, length {len(TOKEN)})\n"
            f"getMe: {STATUS['getMe']}\n"
            f"setWebhook: {STATUS['setWebhook']}\n"
            f"zone alerts: {STATUS['alerts']}\n"
            f"news alerts: {STATUS['news_alerts']}\n"
            f"twelvedata key set: {'yes' if market.TD_KEY and market.TD_KEY != 'proxy-injected' else 'NO'}\n")


def setup_identity():
    global BOTNAME
    me = tg("getMe")
    BOTNAME = me.get("result", {}).get("username", "") if me.get("ok") else ""
    STATUS["getMe"] = f"ok @{BOTNAME}" if me.get("ok") else f"FAILED {me.get('description', '')}"
    cmds = [
        {"command": "mapping", "description": "Chart 6 TF (D1–M5) dengan zon; /mapping h4 untuk satu TF"},
        {"command": "direction", "description": "Bias gold sekarang + zon BUY/SELL"},
        {"command": "zones", "description": "Zon support & resistance harian"},
        {"command": "news", "description": "News high impact USD minggu ini"},
        {"command": "prediction", "description": "Senario gold untuk news high impact seterusnya (cth /prediction cpi)"},
        {"command": "price", "description": "Harga gold sekarang + high/low hari ini"},
        {"command": "outlook", "description": "Outlook harian ZIQFX hari ini"},
        {"command": "session", "description": "Outlook sesi terkini (Asia / London / New York)"},
        {"command": "lot", "description": "Kalkulator lot: /lot modal risk% SLpoint (cth /lot 1000 1 5)"},
        {"command": "help", "description": "Senarai command"},
    ]
    # groups use the all_group_chats list when one exists, so keep every scope in sync
    for scope in ({"type": "default"}, {"type": "all_group_chats"}):
        tg("setMyCommands", {"commands": cmds, "scope": scope})
    print(f"bot @{BOTNAME or '?'} ready", flush=True)


ALERT_CHAT = os.environ.get("ALERT_CHAT_ID") or (sorted(ALLOWED)[0] if ALLOWED else "")
ALERT_EVERY = int(os.environ.get("ALERT_EVERY_MIN", "15"))
ALERTS_ON = os.environ.get("ZONE_ALERTS", "on").lower() not in ("off", "0", "false", "no")
_sent = set()


def alert_check(now=None):
    """One zone-alert pass: post to the group when the latest M5 bar first touches an outlook zone."""
    now = now or datetime.now(market.MYT)
    if not market.is_market_open_now(now):
        return 0
    day = content.trading_days(now)[0]
    txt = content.fetch(f"outlooks/{day}.md", ttl=600)
    zones = content.outlook_zones(txt) if txt else []
    if not zones:
        return 0
    m5 = market.bars("m5")
    hits = content.new_touches(m5, zones, day, _sent)
    for zn in hits:
        _sent.add((day, zn["num"]))
        send_text(ALERT_CHAT, content.alert_text(zn, m5[-1]["c"]))
    STATUS["alerts"] = f"last check {now:%Y-%m-%d %H:%M} MYT, {len(zones)} zones, sent today {sum(1 for k in _sent if k[0] == day)}"
    return len(hits)


def alert_loop():
    while True:
        try:
            alert_check()
        except Exception as e:
            STATUS["alerts"] = f"error {type(e).__name__}"
        time.sleep(ALERT_EVERY * 60)


NEWS_ON = os.environ.get("NEWS_ALERTS", "on").lower() not in ("off", "0", "false", "no")
NEWS_LEADS = tuple(sorted({int(x) for x in os.environ.get("NEWS_ALERT_LEADS", "30,5").split(",") if x.strip().isdigit()},
                          reverse=True)) or news.LEADS
_news_sent = set()


def _zones_and_price(now):
    """Today's outlook zones and the latest M5 close (cached bars); ((), None) when unavailable."""
    try:
        txt = content.fetch(f"outlooks/{content.trading_days(now)[0]}.md", ttl=600)
        zones = content.outlook_zones(txt) if txt else []
        if not zones:
            return (), None
        return zones, market.bars("m5")[-1]["c"]
    except Exception:
        return (), None


def news_alert_check(now=None):
    """One countdown pass: post once per lead (default 30 and 5 min) before each high-impact USD release."""
    now = now or datetime.now(market.MYT)
    due = news.due_alerts(news._load(), now, _news_sent, NEWS_LEADS)
    for a in due:
        _news_sent.update(a["keys"])
        zones, price = _zones_and_price(now)
        send_text(ALERT_CHAT, news.news_alert_text(a, price, zones))
    STATUS["news_alerts"] = f"last check {now:%Y-%m-%d %H:%M} MYT, sent {len(_news_sent)} marks"
    return len(due)


def news_alert_loop():
    while True:
        try:
            news_alert_check()
        except Exception as e:
            STATUS["news_alerts"] = f"error {type(e).__name__}"
        time.sleep(60)


def keepalive_loop(public):
    """Render free services sleep after 15 min without inbound traffic; ping our own URL."""
    while True:
        time.sleep(600)
        try:
            urllib.request.urlopen(public + "/", timeout=20).read()
        except Exception:
            pass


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
    if ALERTS_ON and ALERT_CHAT:
        threading.Thread(target=alert_loop, daemon=True).start()
    if NEWS_ON and ALERT_CHAT:
        threading.Thread(target=news_alert_loop, daemon=True).start()
    if (ALERTS_ON or NEWS_ON) and ALERT_CHAT and public:
        threading.Thread(target=keepalive_loop, args=(public,), daemon=True).start()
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
