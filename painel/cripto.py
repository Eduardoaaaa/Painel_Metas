"""AES-GCM + PBKDF2-SHA256, compatível com a Web Crypto API do navegador."""
from __future__ import annotations

import base64
import hashlib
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


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hash_login(salt_b64: str, login: str) -> str:
    """Identificador do usuário na página (o login em si não aparece)."""
    return hashlib.sha256(f"{salt_b64}|{login}".encode("utf-8")).hexdigest()[:24]


def pacote_usuarios(recortes: dict[str, dict], usuarios: list[dict], salt: bytes,
                    iteracoes: int = ITERACOES) -> dict:
    """Um bloco cifrado por recorte (chave aleatória) e, para cada usuário, essa chave
    cifrada com a senha dele (PBKDF2 com salt + login). usuarios: login, senha, perfil, nome, escopo."""
    salt_b64, ids, blocos, chaves = _b64(salt), {}, {}, {}
    for i, (escopo, dados) in enumerate(recortes.items()):
        chave, iv = AESGCM.generate_key(bit_length=256), os.urandom(12)
        texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ids[escopo], chaves[escopo] = f"d{i}", chave
        blocos[f"d{i}"] = {"iv": _b64(iv), "ct": _b64(AESGCM(chave).encrypt(iv, texto, None))}
    contas = {}
    for u in usuarios:
        login = u["login"]
        kek = _chave(u["senha"], salt + login.encode("utf-8"), iteracoes)
        iv = os.urandom(12)
        segredo = json.dumps({"k": _b64(chaves[u["escopo"]]), "p": u["perfil"], "n": u.get("nome") or login},
                             ensure_ascii=False).encode("utf-8")
        contas[hash_login(salt_b64, login)] = {"d": ids[u["escopo"]], "iv": _b64(iv),
                                               "ct": _b64(AESGCM(kek).encrypt(iv, segredo, None))}
    return {"v": 2, "salt": salt_b64, "iter": iteracoes, "dados": blocos, "usuarios": contas}


def abrir_usuario(pacote: dict, login: str, senha: str) -> tuple[dict, dict]:
    """Mesmo caminho da página: devolve (perfil, dados). Usado nos testes."""
    login = login.strip().lower()
    conta = pacote["usuarios"][hash_login(pacote["salt"], login)]
    kek = _chave(senha, base64.b64decode(pacote["salt"]) + login.encode("utf-8"), int(pacote["iter"]))
    segredo = json.loads(AESGCM(kek).decrypt(base64.b64decode(conta["iv"]), base64.b64decode(conta["ct"]), None))
    bloco = pacote["dados"][conta["d"]]
    dados = AESGCM(base64.b64decode(segredo["k"])).decrypt(base64.b64decode(bloco["iv"]), base64.b64decode(bloco["ct"]), None)
    return segredo, json.loads(dados)


def decifrar(payload: dict, senha: str) -> dict:
    d = lambda k: base64.b64decode(payload[k])  # noqa: E731
    chave = _chave(senha, d("salt"), int(payload["iter"]))
    return json.loads(AESGCM(chave).decrypt(d("iv"), d("ct"), None).decode("utf-8"))
