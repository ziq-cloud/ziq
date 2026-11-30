"""Send a text post and/or a video to a Telegram chat using TELEGRAM_BOT_TOKEN.

Usage:
  python3 edu_video/send_telegram.py --chat -1004465547435 --text post.txt --video out/video.mp4 \
      --cover out/video_cover.jpg --caption "Video: Top-Down Analysis"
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
    args = ap.parse_args(argv)
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: env TELEGRAM_BOT_TOKEN tiada", file=sys.stderr)
        return 2
    try:
        if args.text:
            with open(args.text, encoding="utf-8") as fh:
                r = send_text(token, args.chat, fh.read())
            print("text ok", r["result"]["message_id"])
        if args.video:
            if os.path.getsize(args.video) > 49 * 1024 * 1024:
                raise RuntimeError("video melebihi had 50MB Telegram")
            r = send_video(token, args.chat, args.video, args.caption, args.cover)
            print("video ok", r["result"]["message_id"])
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
