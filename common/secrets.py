"""Шифрование значений настроек и полей рецептур/проектов в saves/ (пароль сеанса).

Формат (не менять — им записаны файлы настроек у пользователей)::

    iv (16 байт) || AES-CFB-8(ключ, iv, сообщение || hex(SHA256(сообщение)))

Ключ — 16 hex-символов MD5 от пароля. Это НЕ стойкая защита:

* значения настроек, кроме пароля, шифруются общеизвестным ключом ``DEFAULT_KEY`` —
  это обфускация, а не секретность;
* пароль входа проверяется расшифровкой известного текста; MD5 без соли и 64 бита ключа
  позволяют перебор офлайн; MAC нет; сменить или восстановить пароль нельзя.

Смена формата требует миграции настроек и saves/ — проект: docs/encryption-migration.md.
"""
import hmac
import logging

from Crypto.Cipher import AES
from Crypto.Hash import MD5, SHA256
from Crypto.Random import get_random_bytes

DEFAULT_KEY = "Hello, Интерлакокраска!"

_BLOCK = AES.block_size
_DIGEST_HEX = SHA256.digest_size * 2


class Secrets:
    # Пароль текущего сеанса (задаётся после успешного входа).
    password = None

    def encrypt_data(self, data: str, password=None) -> bytes:
        try:
            return self.symmetric_encrypt(data.encode(), DEFAULT_KEY if password is None else password)
        except Exception as e:
            logging.error(e, exc_info=True)
            raise

    def decrypt_data(self, data: bytes, password=None) -> bytes:
        """Расшифровать; ValueError при неверном пароле или повреждённых данных.

        Неверный пароль — штатная ситуация (вход), поэтому в лог не пишется.
        """
        return self.symmetric_decrypt(data, DEFAULT_KEY if password is None else password)

    @staticmethod
    def transform_password(password_str: str) -> str:
        h = MD5.new()
        h.update(password_str.encode())
        return h.hexdigest()[5:21]

    def symmetric_encrypt(self, message: bytes, key: str) -> bytes:
        key_bytes = self.transform_password(key).encode()
        message_with_hash = message + SHA256.new(message).hexdigest().encode()
        iv = get_random_bytes(_BLOCK)
        cipher = AES.new(key_bytes, AES.MODE_CFB, iv)
        return iv + cipher.encrypt(message_with_hash)

    def symmetric_decrypt(self, encr_message: bytes, key: str) -> bytes:
        encr_message = bytes(encr_message)
        if len(encr_message) < _BLOCK + _DIGEST_HEX:
            raise ValueError("Слишком короткие зашифрованные данные")
        key_bytes = self.transform_password(key).encode()
        # Раньше здесь расшифровывалось всё сообщение со случайным IV и отбрасывался первый блок
        # (в CFB-8 это давало тот же результат). Теперь IV честно берётся из сообщения.
        cipher = AES.new(key_bytes, AES.MODE_CFB, encr_message[:_BLOCK])
        decrypted = cipher.decrypt(encr_message[_BLOCK:])
        message, digest = decrypted[:-_DIGEST_HEX], decrypted[-_DIGEST_HEX:]
        expected = SHA256.new(message).hexdigest().encode()
        if not hmac.compare_digest(expected, digest):
            raise ValueError("Неверный пароль или повреждённые данные")
        return message
