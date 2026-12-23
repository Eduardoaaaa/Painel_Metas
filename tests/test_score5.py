from datetime import date, datetime

import pandas as pd

from painel import score5 as s5
from painel.dados import ler_compras_mes, ler_notas_mes
from painel.perfis import recorte
from tests.test_calculo import D27, DIAS_NOV, EQUIPE, METAS, PRODUTOS, item, vendas

CERV = pd.DataFrame([(982, "SKOL 600ML", "Cerveja TT"), (988, "BRAHMA CHOPP 600ML", "Cerveja TT"),
                     (1388, "SKOL GFA VD 1L", "Cerveja TT"), (50, "GUARANA 2L", "NAB"), (60, "SKOL BEATS SENSES LT", "Cerveja TT")],
                    columns=["cod", "nom_prod", "tipo_prod"])
BASE = pd.DataFrame([(10, 101, "CORE", "S5 BAR", 1000.0)], columns=["pdv", "rn", "base", "nome", "meta"])
SKUS = {"SK 600": 1, "BC 600": 0, "SK 300": 0, "SK 1000": 0, "OUTROS 600": 0}
PF = {10: {"metas": {"inteira": 2, "rgb": 2}, "skus": SKUS}}


def ped(cod, desc, rs, numero=7, entrega=date(2026, 12, 16), cliente=10):
    return dict(cod_cliente=cliente, cod_produto=cod, desc_produto=desc, valor_liquido_item=rs, numero_pedido=numero,
                data_entrega=entrega)


def notas(*linhas):
    return pd.DataFrame(linhas, columns=["cliente", "cod", "produto", "data", "emissao", "pedido", "rs"])


def calc(nts, peds):
    cols = ["cod_cliente", "cod_produto", "desc_produto", "valor_liquido_item", "numero_pedido", "data_entrega"]
    dias = [date(2026, 12, d) for d in (9, 10, 11, 16)]
    return s5.montar(BASE, PF, nts, pd.DataFrame(peds, columns=cols), CERV, date(2026, 12, 16), dias)


def test_coluna_do_produto():
    f = s5.coluna_do_produto
    assert f("SKOL 600ML", "CORE") == "SK 600" and f("SKOL GFA VD 1L 2,99", "CORE") == "SK 1000"
    assert f("Skol Puro Malte 600Ml", "CORE") == "OUTROS 600"
    assert f("CORONITA EXTRA N OW 210ML", "HIGH END") == "COR LN"
    assert f("BUDWEISER ZERO LONG NECK 330ML", "HIGH END") == "BUD LN ZERO"
    assert f("SKOL 600ML", "HIGH END") is None                  # marca core não conta no High End
    assert f("SKOL LATA 350ML", "CORE") is None and f("SKOL BEATS SENSES 600ML", "CORE") is None


def test_faturamento_so_cerveja_do_mes_mais_pedido_sem_nota():
    d1 = date(2026, 12, 1)
    r = calc(notas((10, 982, "", d1, d1, "5", 300.0), (10, 50, "", d1, d1, "5", 999.0),           # NAB não conta
                   (10, 60, "", d1, d1, "5", 999.0),                                               # nem Beats
                   (10, 982, "", d1, date(2026, 11, 30), "4", 999.0)),                             # mês anterior
             [ped(988, "BRAHMA CHOPP 600ML", 100.0), ped(982, "SKOL 600ML", 50.0, numero=5),       # 5 já virou nota
              ped(50, "GUARANA 2L", 70.0), ped(982, "SKOL 600ML", 60.0, entrega=date(2027, 1, 2))])
    c = r["clientes"][0]
    assert (c["f"], c["p"], c["n"]) == (300.0, 100.0, "BAR")


def test_portfolio_soma_sku_do_pedido_uma_vez_e_exige_os_dois():
    c = calc(None, [ped(982, "SKOL 600ML", 1.0)])["clientes"][0]
    assert [(i["j"], i["p"]) for i in c["i"]] == [(1, 0), (1, 0)]      # Skol 600 já estava no Planificador
    c = calc(None, [ped(1388, "SKOL GFA VD 1L", 1.0)])["clientes"][0]
    assert [(i["j"], i["p"]) for i in c["i"]] == [(1, 0), (1, 1)] and not s5.ideal(c)   # só o RGB fechou
    c = calc(None, [ped(988, "BRAHMA CHOPP 600ML", 1.0)])["clientes"][0]
    assert s5.ideal(c) and not s5.ideal(c, com_pedidos=False)


def test_avisa_dias_sem_nota():
    d = date(2026, 12, 9)
    assert calc(notas((10, 982, "", d, d, "5", 1.0)), [])["sem_nota"] == ["2026-12-10", "2026-12-11"]


def test_notas_marca_bonificacao_e_ignora_cancelada(tmp_path):
    linhas = [(51, 10, 982, " ", "2026-12-01", 7, 10.0), (52, 10, 982, " ", "2026-12-01", 8, 20.0),
              (51, 10, 982, "RECUSA", "2026-12-01", 9, 40.0)]
    arq = tmp_path / "m.xlsx"
    pd.DataFrame(linhas, columns=["Tipo movto", "Cliente", "Produto", "Mot. Cancelamento", "Emissao", "Nr. Pedido",
                                  "Total"]).to_excel(arq, index=False)
    n = ler_notas_mes(arq)
    assert n["rs"].tolist() == [10.0, 20.0] and n["bonif"].tolist() == [False, True] and n["pedido"].tolist() == ["7", "8"]
    assert len(ler_compras_mes(arq, n.assign(data=n["emissao"]))) == 1      # bonificação não conta como compra


def test_recorte_por_perfil():
    score = {"clientes": [{"c": 1, "s": 101}, {"c": 2, "s": 201}, {"c": 3, "s": 997}]}
    v = vendas(item(setor=101, produto=1), item(setor=201, produto=3, pedido=2))
    ver = lambda e: [c["c"] for c in recorte(e, v, PRODUTOS, METAS, EQUIPE, DIAS_NOV, datetime(2026, 11, 26),
                                             score5=score).get("score5", {"clientes": []})["clientes"]]
    assert ver("tudo") == [1, 2, 3] and ver("mesa:MESA A") == [1] and ver("setor:201") == [2] and ver("mkp") == []


def test_planificador_marca_cada_sku():
    sc = calc(notas(), [ped(988, "BRAHMA CHOPP 600ML", 50.0)])
    inteira = next(i for i in sc["clientes"][0]["i"] if i["n"] == "Inteira")
    k = dict(inteira["k"])
    assert k["SK 600"] == 1 and k["BC 600"] == 2      # comprou / em pedido
    assert k["OUTROS 600"] == 3                        # não dá para oferecer
    assert sc["nomes"]["BC 600"] == "Brahma Chopp 600 ml"


def test_sku_da_nota_do_mes_conta_como_comprado():
    nt = notas((10, 988, "BRAHMA CHOPP 600", date(2026, 12, 15), date(2026, 12, 15), "9", 50.0))
    inteira = next(i for i in calc(nt, [])["clientes"][0]["i"] if i["n"] == "Inteira")
    assert inteira["j"] == 2 and dict(inteira["k"])["BC 600"] == 1     # Skol do Planificador + Brahma da nota


def test_corona_600_fora_do_portfolio():
    assert s5.coluna_do_produto("Corona Extra N One Way 600Ml", "HIGH END") is None
    assert "COR 600" not in s5._colunas_do_item("600", "HIGH END", {"COR 600": 1, "STL 600": 0})
