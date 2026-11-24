"""Short-lived user-code encryption for the API and worker."""

import json
import re

from cryptography.fernet import Fernet, InvalidToken


class DeviceCodeError(ValueError):
    pass


class DeviceCodeCipher:
    def __init__(self, key: str):
        if not isinstance(key, str):
            raise DeviceCodeError("The device-code encryption key is invalid.")
        try:
            self._cipher = Fernet(key.encode("ascii"))
        except (ValueError, UnicodeError):
            raise DeviceCodeError("The device-code encryption key is invalid.") from None

    def encrypt(self, user_code: str, resource_id: str, operation_id: str) -> str:
        if (
            not isinstance(user_code, str)
            or not re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", user_code)
            or not resource_id
            or not operation_id
        ):
            raise DeviceCodeError("The device-code payload is invalid.")
        payload = json.dumps(
            {"user_code": user_code, "resource_id": resource_id, "operation_id": operation_id},
            separators=(",", ":"),
        ).encode("utf-8")
        return self._cipher.encrypt(payload).decode("ascii")

    def decrypt(self, ciphertext: str, resource_id: str, operation_id: str) -> str:
        if not isinstance(ciphertext, str) or not resource_id or not operation_id:
            raise DeviceCodeError("The device-code payload is invalid.")
        try:
            payload = json.loads(self._cipher.decrypt(ciphertext.encode("ascii")))
        except (InvalidToken, ValueError, UnicodeError):
            raise DeviceCodeError("The device-code payload could not be decrypted.") from None
        if (
            not isinstance(payload, dict)
            or payload.get("resource_id") != resource_id
            or payload.get("operation_id") != operation_id
            or not isinstance(payload.get("user_code"), str)
            or not re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", payload["user_code"])
        ):
            raise DeviceCodeError("The device-code payload is not bound to this activation.")
        return payload["user_code"]
