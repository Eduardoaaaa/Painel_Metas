from datetime import datetime

import pandas as pd
import pytest
from cryptography.exceptions import InvalidTag

from painel.cripto import abrir_usuario, pacote_usuarios
from painel.dados import ler_usuarios
from painel.perfis import escopo_do_usuario, recorte
from tests.test_calculo import D27, D30, DIAS_NOV, EQUIPE, METAS, PRODUTOS, item, vendas

AGORA = datetime(2026, 11, 26, 12, 0)
V = vendas(item(setor=101, produto=1, hl=1.0, rs=100.0), item(setor=101, produto=3, rs=70.0, pedido=2),
           item(setor=201, produto=4, rs=200.0, cliente=20, pedido=3), item(setor=201, produto=2, rs=50.0, cliente=20, pedido=3))


def rec(escopo, v=V):
    return recorte(escopo, v, PRODUTOS, METAS, EQUIPE, DIAS_NOV, AGORA)


def test_escopos():
    assert escopo_do_usuario("diretoria", "") == "tudo" and escopo_do_usuario("tv", "") == "tudo"
    assert escopo_do_usuario("gerente", "MESA A") == "mesa:MESA A"
    assert escopo_do_usuario("vendedor", "101") == "setor:101"
    assert escopo_do_usuario("mkp", "") == "mkp"


def test_recorte_mesa_so_tem_a_mesa():
    d = rec("mesa:MESA A")
    assert [v["setor"] for v in d["vendedores"]] == [101] and list(d["mesas"]) == ["MESA A"]
    assert {i["setor"] for i in d["itens"]} == {101}
    assert d["escopo"] == "mesa" and "avisos" not in d and "risco" not in d


def test_recorte_vendedor_so_ele():
    d = rec("setor:201")
    assert [v["setor"] for v in d["vendedores"]] == [201]
    assert {i["setor"] for i in d["itens"]} == {201}


def test_recorte_mkp_so_mkp_com_red_bull_na_meta():
    d = rec("mkp")
    assert set(d["kpis"]) <= {"MKP"} | {k for k, x in d["kpis"].items() if x["meta"] is None}
    assert d["kpis"]["MKP"]["dia"] == 270.0  # Ypê 70 + Red Bull 200
    assert {i["categoria"] for i in d["itens"]} == {"MKP", "NAB e MKP"}
    assert {v["setor"] for v in d["vendedores"]} == {101, 201}


def test_recorte_usa_proxima_entrega_da_base_inteira():
    # o vendedor 201 só tem venda agendada para o dia 30: não pode virar "próxima entrega" dele
    v = vendas(item(setor=101, entrega=D27), item(setor=201, entrega=D30, rs=999.0))
    d = rec("setor:201", v)
    assert d["proxima_entrega"] == D27.isoformat() and d["dia"]["rs"] == 0


def test_recorte_mesa_inexistente():
    with pytest.raises(ValueError):
        rec("mesa:MESA Z")


def test_pacote_cada_usuario_abre_so_o_seu():
    recs = {"tudo": {"x": 1}, "setor:101": {"x": 2}}
    us = [{"login": "dir", "senha": "senha-dir", "perfil": "diretoria", "nome": "Diretoria", "escopo": "tudo"},
          {"login": "ana", "senha": "senha-ana", "perfil": "vendedor", "nome": "", "escopo": "setor:101"}]
    p = pacote_usuarios(recs, us, b"0123456789abcdef", iteracoes=1000)
    assert p["v"] == 2 and len(p["dados"]) == 2 and len(p["usuarios"]) == 2
    assert "ana" not in str(p["usuarios"])
    seg, d = abrir_usuario(p, " ANA ", "senha-ana")
    assert d == {"x": 2} and seg["p"] == "vendedor" and seg["n"] == "ana"
    assert abrir_usuario(p, "dir", "senha-dir")[1] == {"x": 1}
    with pytest.raises(InvalidTag):
        abrir_usuario(p, "ana", "senha-dir")


def test_ler_usuarios(tmp_path):
    arq = tmp_path / "usuarios.xlsx"
    pd.DataFrame([["Dir", "abc12345", "Diretoria", "", "Diretoria"], ["gA", "x1234567", "Gerente", "A", ""],
                  ["ana", "y1234567", "vendedor", 101, "Ana"], ["mk", "z1234567", "MKP", "", ""]],
                 columns=["Login", "Senha", "Perfil", "Acesso", "Nome"]).to_excel(arq, index=False)
    u = ler_usuarios(arq)
    assert list(u["login"]) == ["dir", "ga", "ana", "mk"]
    assert list(u["acesso"]) == ["", "MESA A", "101", ""]
    assert list(u["perfil"]) == ["diretoria", "gerente", "vendedor", "mkp"]


def test_ler_usuarios_erros(tmp_path):
    arq = tmp_path / "usuarios.xlsx"
    pd.DataFrame([["a", "", "chefe", ""], ["a", "s", "vendedor", ""]],
                 columns=["Login", "Senha", "Perfil", "Acesso"]).to_excel(arq, index=False)
    with pytest.raises(ValueError) as e:
        ler_usuarios(arq)
    msg = str(e.value)
    assert "senha em branco" in msg and "inválido" in msg and "repetido" in msg and "código do setor" in msg


def test_recorte_leva_so_as_tarefas_do_perfil():
    from datetime import date
    t = pd.DataFrame([{"visita": date(2026, 11, 26), "pdv": 10, "setor": s, "categoria": k, "completa": False,
                       "texto": "x", "qsol": None, "qcomp": None, "st": 0, "pr": ""}
                      for s, k in [(101, "Cerveja"), (101, "MKP"), (201, "MKP")]])
    v = recorte("setor:101", V, PRODUTOS, METAS, EQUIPE, DIAS_NOV, AGORA, tarefas=t)
    assert {(x["s"], x["k"]) for x in v["tarefas"]["linhas"]} == {(101, "Cerveja"), (101, "MKP")}
    m = recorte("mkp", V, PRODUTOS, METAS, EQUIPE, DIAS_NOV, AGORA, tarefas=t)
    assert {(x["s"], x["k"]) for x in m["tarefas"]["linhas"]} == {(101, "MKP"), (201, "MKP")}
