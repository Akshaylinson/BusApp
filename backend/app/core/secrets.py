import os
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet


def secret(name, default=""):
    path = os.getenv(name + "_FILE")
    return Path(path).read_text().strip() if path else default


@lru_cache
def cipher():
    key = secret("DEVICE_ENCRYPTION_KEY")
    return Fernet(key.encode()) if key else None


def seal(value):
    return "sealed:" + cipher().encrypt(value.encode()).decode() if cipher() else value


def unseal(value):
    return (
        cipher().decrypt(value[7:].encode()).decode()
        if value.startswith("sealed:") and cipher()
        else value
    )
