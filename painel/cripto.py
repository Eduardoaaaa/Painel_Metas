"""AES-GCM + PBKDF2-SHA256, compatível com a Web Crypto API do navegador."""
from __future__ import annotations

import base64
import json
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ITERACOES = 200_000


def _chave(senha: str, salt: bytes, iteracoes: int) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iteracoes)
    return kdf.derive(senha.encode("utf-8"))


def cifrar(dados: dict, senha: str, iteracoes: int = ITERACOES, salt: bytes | None = None) -> dict:
    """salt fixo (persistido pelo gerador) permite 'lembrar neste aparelho' entre publicações."""
    salt, iv = salt or os.urandom(16), os.urandom(12)
    texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(_chave(senha, salt, iteracoes)).encrypt(iv, texto, None)  # tag no fim
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return {"salt": b64(salt), "iv": b64(iv), "ct": b64(ct), "iter": iteracoes}


def decifrar(payload: dict, senha: str) -> dict:
    d = lambda k: base64.b64decode(payload[k])  # noqa: E731
    chave = _chave(senha, d("salt"), int(payload["iter"]))
    return json.loads(AESGCM(chave).decrypt(d("iv"), d("ct"), None).decode("utf-8"))
