from cryptography.fernet import Fernet

from src.base import ENCRYPTION_KEY


def encrypt(data: str) -> str:
    f = Fernet(ENCRYPTION_KEY)
    encrypted = f.encrypt(data.encode(encoding="utf-8"))
    return encrypted.decode(encoding="utf-8")


def decrypt(data: str) -> str:
    f = Fernet(ENCRYPTION_KEY)
    decrypted = f.decrypt(data)
    return decrypted.decode(encoding="utf-8")
