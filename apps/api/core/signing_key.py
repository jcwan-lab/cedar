from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def load_signing_key(filename: str) -> rsa.RSAPrivateKey:
    key = serialization.load_pem_private_key(Path(filename).read_bytes(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise ValueError("Expected an RSA signing key of at least 2048 bits")
    return key
