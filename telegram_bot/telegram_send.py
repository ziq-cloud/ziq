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


def _post_json(token: str, method: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result.get('description')}")
    return result


def send_poll(token: str, chat_id: str, question: str, options: list[str]) -> None:
    _post_json(
        token,
        "sendPoll",
        {
            "chat_id": chat_id,
            "question": question,
            "options": options,
            "is_anonymous": True,
        },
    )


def send_message(token: str, chat_id: str, text: str) -> int:
    """Hantar teks dan pulangkan message_id (untuk pin)."""
    result = _post_json(token, "sendMessage", {"chat_id": chat_id, "text": text})
    return int(result["result"]["message_id"])


def pin_message(token: str, chat_id: str, message_id: int) -> None:
    _post_json(
        token,
        "pinChatMessage",
        {"chat_id": chat_id, "message_id": message_id, "disable_notification": True},
    )


def unpin_message(token: str, chat_id: str, message_id: int) -> None:
    _post_json(
        token, "unpinChatMessage", {"chat_id": chat_id, "message_id": message_id}
    )
