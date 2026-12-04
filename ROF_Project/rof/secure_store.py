"""Optional encryption at rest for UPLOADED SOURCE DOCUMENTS (the most sensitive raw inputs) using Fernet (AES-128-CBC + HMAC).
Key comes from the ROF_DATA_KEY environment variable only (generate with `python -m rof keygen`); it is never written to disk or git.
Derived artifacts (profiles, results, audit log) are NOT encrypted by the application: put the data directory on an encrypted volume."""
from __future__ import annotations
import os
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken

class NoKey(Exception): pass

def key_from_env(env=None):
    k = (os.environ if env is None else env).get("ROF_DATA_KEY")
    return k.encode() if k else None

def new_key(): return Fernet.generate_key().decode()

def write_encrypted(path: Path, data: bytes, key: bytes) -> Path:
    out = Path(str(path) + ".enc"); out.write_bytes(Fernet(key).encrypt(data)); return out

def read_encrypted(path: Path, key: bytes) -> bytes:
    try: return Fernet(key).decrypt(Path(path).read_bytes())
    except InvalidToken: raise NoKey("wrong key or tampered file") from None
