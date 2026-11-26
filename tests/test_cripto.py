import base64
import json

import pytest
from cryptography.exceptions import InvalidTag

from painel.cripto import cifrar, decifrar

DADOS = {"clientes": [{"nome": "BAR DO ZE"}], "valor": 1.5}


def test_cifra_decifra_roundtrip():
    p = cifrar(DADOS, "segredo", iteracoes=1000)
    assert set(p) == {"salt", "iv", "ct", "iter"} and p["iter"] == 1000
    assert decifrar(p, "segredo") == DADOS


def test_salt_fixo_mantem_chave_e_iv_muda():
    salt = b"0123456789abcdef"
    a = cifrar(DADOS, "segredo", iteracoes=1000, salt=salt)
    b = cifrar(DADOS, "segredo", iteracoes=1000, salt=salt)
    assert a["salt"] == b["salt"] and a["iv"] != b["iv"]
    assert decifrar(b, "segredo") == DADOS


def test_senha_errada_falha():
    p = cifrar(DADOS, "segredo", iteracoes=1000)
    with pytest.raises(InvalidTag):
        decifrar(p, "outra")


def test_payload_nao_contem_texto_claro():
    p = cifrar(DADOS, "segredo", iteracoes=1000)
    bruto = json.dumps(p) + base64.b64decode(p["ct"]).decode("latin1")
    assert "BAR DO ZE" not in bruto
