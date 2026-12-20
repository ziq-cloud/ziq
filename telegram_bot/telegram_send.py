"""Hantar gambar dan poll ke Telegram (Bot API)."""

from __future__ import annotations

import json
import urllib.request
import uuid

CAPTION_LIMIT = 1024


def _check(resp_body: bytes) -> None:
    result = json.loads(resp_body)
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result.get('description')}")


def send_photo(token: str, chat_id: str, png: bytes, caption: str = "") -> None:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("chat_id", chat_id), ("caption", caption[:CAPTION_LIMIT])):
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="quote.png"\r\n'
        "Content-Type: image/png\r\n\r\n".encode()
        + png
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        _check(resp.read())


def send_poll(token: str, chat_id: str, question: str, options: list[str]) -> None:
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPoll",
        data=json.dumps(
            {
                "chat_id": chat_id,
                "question": question,
                "options": options,
                "is_anonymous": True,
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        _check(resp.read())
