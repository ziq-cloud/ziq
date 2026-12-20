"""Send a text post and/or a video to a Telegram chat using TELEGRAM_BOT_TOKEN.

Usage:
  python3 edu_video/send_telegram.py --chat -1004465547435 --text post.txt --video out/video.mp4 \
      --cover out/video_cover.jpg --caption "Video: Top-Down Analysis"
  python3 edu_video/send_telegram.py --chat -1004465547435 --poll quiz.json
  python3 edu_video/send_telegram.py --chat -1004465547435 --text index.txt --pin

quiz.json: {"question": "...", "options": ["A", "B", "C", "D"], "correct": 1, "explanation": "..."}
Only chats listed in EDU_ALLOWED_CHATS (comma separated; default the education channel) are
accepted, so the bot's other groups are never posted to by mistake.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import urllib.request
import uuid

API = "https://api.telegram.org/bot{token}/{method}"
ALLOWED = [c.strip() for c in os.environ.get("EDU_ALLOWED_CHATS", "-1004465547435").split(",") if c.strip()]


def _call(token: str, method: str, body: bytes, ctype: str, timeout: int) -> dict:
    req = urllib.request.Request(API.format(token=token, method=method), data=body,
                                 headers={"Content-Type": ctype}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        result = json.loads(resp.read())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram {method} error: {result.get('description')}")
    return result


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, path in files.items():
        name = os.path.basename(path)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            data = fh.read()
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def send_text(token: str, chat: str, text: str) -> dict:
    body = json.dumps({"chat_id": chat, "text": text[:4096]}).encode()
    return _call(token, "sendMessage", body, "application/json", 30)


def send_poll(token: str, chat: str, quiz: dict) -> dict:
    opts = [str(o)[:100] for o in quiz["options"]][:10]
    correct = int(quiz["correct"])
    if len(opts) < 2 or not 0 <= correct < len(opts):
        raise ValueError("kuiz perlukan >=2 pilihan dan 'correct' yang sah")
    payload = {"chat_id": chat, "question": str(quiz["question"])[:300],
               "options": [{"text": o} for o in opts], "type": "quiz",
               "correct_option_id": correct, "is_anonymous": True}
    if quiz.get("explanation"):
        payload["explanation"] = str(quiz["explanation"])[:200]
    return _call(token, "sendPoll", json.dumps(payload).encode(), "application/json", 30)


def pin(token: str, chat: str, message_id: int) -> dict:
    body = json.dumps({"chat_id": chat, "message_id": message_id, "disable_notification": True}).encode()
    return _call(token, "pinChatMessage", body, "application/json", 30)


def send_video(token: str, chat: str, video: str, caption: str = "", cover: str | None = None,
               width: int = 1080, height: int = 1920) -> dict:
    fields = {"chat_id": chat, "caption": caption[:1024], "supports_streaming": "true",
              "width": str(width), "height": str(height)}
    files = {"video": video}
    if cover:
        files["thumbnail"] = cover
    body, ctype = multipart(fields, files)
    return _call(token, "sendVideo", body, ctype, 300)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hantar post/video ke Telegram")
    ap.add_argument("--chat", required=True)
    ap.add_argument("--text", help="fail teks post")
    ap.add_argument("--video")
    ap.add_argument("--cover")
    ap.add_argument("--caption", default="")
    ap.add_argument("--poll", help="fail JSON kuiz")
    ap.add_argument("--pin", action="store_true", help="pin mesej teks yang dihantar")
    args = ap.parse_args(argv)
    if args.chat not in ALLOWED:
        print(f"Error: chat {args.chat} bukan dalam EDU_ALLOWED_CHATS", file=sys.stderr)
        return 1
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: env TELEGRAM_BOT_TOKEN tiada", file=sys.stderr)
        return 2
    try:
        if args.text:
            with open(args.text, encoding="utf-8") as fh:
                r = send_text(token, args.chat, fh.read())
            mid = r["result"]["message_id"]
            print("text ok", mid)
            if args.pin:
                pin(token, args.chat, mid)
                print("pin ok", mid)
        if args.video:
            if os.path.getsize(args.video) > 49 * 1024 * 1024:
                raise RuntimeError("video melebihi had 50MB Telegram")
            r = send_video(token, args.chat, args.video, args.caption, args.cover)
            print("video ok", r["result"]["message_id"])
        if args.poll:
            with open(args.poll, encoding="utf-8") as fh:
                r = send_poll(token, args.chat, json.load(fh))
            print("poll ok", r["result"]["message_id"])
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
