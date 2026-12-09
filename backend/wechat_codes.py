"""Short-lived, context-bound QR payloads. Never include these in logs."""

import json
from datetime import datetime, timezone
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken


class WechatCodeError(ValueError):
    pass


def valid_qr(value: object) -> bool:
    if not isinstance(value, str) or not 1 <= len(value.encode("utf-8")) <= 4096:
        return False
    if any(ord(char) <= 32 or ord(char) == 127 for char in value) or "\\" in value:
        return False
    try:
        url = urlsplit(value)
        return (
            url.scheme == "https" and url.hostname in (
                "work.weixin.qq.com", "wx2.qq.com", "weixin.qq.com", "liteapp.weixin.qq.com",
            )
            and url.username is None and url.password is None and url.port in (None, 443)
        )
    except ValueError:
        return False


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class WechatQrCipher:
    def __init__(self, key: str):
        try:
            self.cipher = Fernet(key.encode("ascii"))
        except (AttributeError, ValueError, UnicodeError):
            raise WechatCodeError("WECHAT_QR_KEY is invalid.") from None

    def encrypt(self, qr: str, resource_id: str, instance_id: str, operation_id: str,
                generation: int, valid_until: datetime) -> str:
        if not valid_qr(qr) or type(generation) is not int or generation < 1:
            raise WechatCodeError("Invalid QR payload.")
        payload = [qr, resource_id, instance_id, operation_id, generation, aware(valid_until).isoformat()]
        return self.cipher.encrypt(json.dumps(payload).encode()).decode("ascii")

    def decrypt(self, ciphertext: str, resource_id: str, instance_id: str, operation_id: str,
                generation: int, valid_until: datetime, now: datetime) -> str:
        try:
            payload = json.loads(self.cipher.decrypt(ciphertext.encode("ascii")))
        except (InvalidToken, ValueError, UnicodeError, AttributeError):
            raise WechatCodeError("QR payload could not be decrypted.") from None
        if (
            not isinstance(payload, list) or len(payload) != 6
            or payload[1:] != [resource_id, instance_id, operation_id, generation, aware(valid_until).isoformat()]
            or aware(valid_until) <= aware(now) or not valid_qr(payload[0])
        ):
            raise WechatCodeError("QR context or validity does not match.")
        return payload[0]
