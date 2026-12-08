from datetime import date

import pandas as pd
import pytest

from painel.tarefas import Prod, avaliar, atualizar_grupos, ler_enunciado, sugerir_codigos

DIA = date(2026, 12, 8)


@pytest.mark.parametrize("texto,qsol,esperado", [
    ("[IMC SKOL] [MISSÃO BEES] Auxilie na cobertura de 1 caixa(s) de SKOL PILSEN LATA 269.", 1, ("caixas", "SKOL PILSEN LATA 269", 1)),
    ("Ajude na venda de 92 caixa(s) de NAB.", 92, ("caixas", "NAB", 92)),
    ("Auxilie o PDV a comprar 12 SKUs distintos de NAB no mês.", 12, ("skus", "NAB", 12)),
    ("[GANHE 1000 PONTOS] 9 SKUs DISTINTOS DE CERVEJA", None, ("skus", "CERVEJA", 9)),
    ("Auxilie o PDV a comprar 4 SKUs distintos de HE LN [Score 100] no mês.", 4, ("skus", "HE LN", 4)),
    ("Auxilie na venda de 1810 reais de CERVEJA no mês.", 1810, ("reais", "CERVEJA", 1810)),
    ("[VM] 1980 reais de RGB", None, ("reais", "RGB", 1980)),
    ("Auxilie na venda de qualquer SKU de MONDELEZ (BIS, TANG, etc.) na seção MONDELEZ.", 1, ("qualquer", "MONDELEZ", 1)),
    ("DIAGEO: Auxilie na venda de SMIRNOFF ou qualquer SKU da indústria na seção DIAGEO.", 1, ("qualquer", "DIAGEO", 1)),
    ("[VM] 5 cxs de RED BULL", None, ("caixas", "RED BULL", 5)),
    ("[IMC CORONA] [VM][IMC CORLN] Auxilie o PDV a concluir a Missão de Corona Long Neck", None, ("caixas", "CORONA LONG NECK", 1)),
    ("BEATS.", 1, ("caixas", "BEATS", 1)),
    ("[VALIDE E GANHE +200 PONTOS FORCE] Ajude na cobertura de qualquer produto. PDV novo ou sem compra há 45 dias.", None,
     ("qualquer", "QUALQUER PRODUTO", 1)),
])
def test_ler_enunciado(texto, qsol, esperado):
    r = ler_enunciado(texto, qsol)
    assert (r.tipo, r.alvo, r.meta) == esperado


def test_ler_enunciado_proativa():
    r = ler_enunciado("[PROATIVA] Ganhe 40 coins por cada SKU de CERVEJA sem compra há 2 meses e fora da aba Portfólio que vender hoje!")
    assert (r.tipo, r.alvo, r.dias) == ("novo_sku", "CERVEJA", 60)


PRODS = [Prod(1, "SKOL LT 269ML SH C15 NPAL", "Cerveja", False, False),
         Prod(2, "SKOL LATA 350ML SH C/12 NPAL", "Cerveja", False, False),
         Prod(3, "ORIGINAL GFA VD 300ML CX C/23", "Cerveja", False, False),
         Prod(4, "ABSOLUT ORIGINAL GARRAFA VIDRO 1 L", "MKP", False, False),
         Prod(5, "PEPSI COLA LATA 350ML SH C/12 NPAL", "NAB", False, False),
         Prod(6, "PEPSI BLACK LT 269ML SH C15 NPAL", "NAB", False, False),
         Prod(7, "H2OH LIMONETO PET 500ML SHRINK C/12 NPAL", "NAB", False, False),
         Prod(8, "CORONITA EXTRA N OW 210ML CX C/4 SIX PACK", "Cerveja", True, False),
         Prod(9, "TRIDENT MENTA ENVELOPE 8G CX C/21", "MKP", False, False),
         Prod(10, "RED BULL BR LATA 250ML SIX PACK NPAL", "NAB e MKP", False, True),
         Prod(11, "BEATS GREEN MIX LT 269ML SH C/8", "Cerveja", False, False),
         Prod(12, "BEATS SENSES LONG NECK 269ML SIX-PACK", "Cerveja", False, False)]


@pytest.mark.parametrize("alvo,cods", [
    ("SKOL PILSEN LATA 269", [1]), ("SKOL PILSEN LATA 350", [2]), ("ORIGINAL LITRINHO", [3]),
    ("ORIGINAL GFA300 CX23", [3]), ("PEPSI LATA 350", [5]), ("H2OH PET 500ML", [7]), ("CORONA LONG NECK 210", [8]),
    ("MONDELEZ", [9]), ("MONDELEZ (TRIDENT, HALLS, ETC.)", [9]), ("MARKETPLACE", [4, 9, 10]), ("NAB", [5, 6, 7, 10]),
    ("MATCH", [11, 12]), ("MATCH LONG NECK", [12]), ("MEGA BRANDS", []),
])
def test_sugerir_codigos(alvo, cods):
    assert sugerir_codigos(alvo, PRODS) == cods


def tarefa(texto, pdv=10, qsol=None, qcomp=None, completa=False):
    return {"visita": DIA, "pdv": pdv, "setor": 101, "categoria": "Cerveja", "completa": completa,
            "texto": texto, "qsol": qsol, "qcomp": qcomp}


def test_avaliar_pelo_enunciado():
    t = pd.DataFrame([
        tarefa("Auxilie na cobertura de 1 caixa(s) de SKOL PILSEN LATA 269.", qsol=1, qcomp=0),     # comprou 2 cx: feita
        tarefa("Ajude na venda de 5 caixa(s) de SKOL PILSEN LATA 269.", qsol=5, qcomp=2),           # 2 + 2 < 5
        tarefa("Auxilie o PDV a comprar 2 SKUs distintos de CERVEJA no mês.", qsol=2, qcomp=0),      # Skol 269 + 350
        tarefa("Auxilie na venda de 300 reais de CERVEJA no mês.", qsol=300, qcomp=150),             # 150 + 200
        tarefa("Auxilie na venda de qualquer SKU de MONDELEZ (BIS, TANG, etc.) na seção MONDELEZ.", qsol=1),
        tarefa("Auxilie na cobertura de 1 caixa(s) de MATCH.", qsol=1),                             # sem produtos
        tarefa("Auxilie na cobertura de 1 caixa(s) de PEPSI LATA 350.", qsol=1, completa=True),
        tarefa("[PROATIVA] Ganhe 40 coins por cada SKU de CERVEJA sem compra há 2 meses e fora da aba Portfólio que vender hoje!"),
        tarefa("Auxilie na cobertura de 1 caixa(s) de SKOL PILSEN LATA 269.", pdv=11, qsol=1),      # outro PDV, sem pedido
    ])
    dia = pd.DataFrame([{"cod_cliente": 10, "cod_produto": 1, "quant_venda": 2.0, "valor_liquido_item": 120.0},
                        {"cod_cliente": 10, "cod_produto": 2, "quant_venda": 1.0, "valor_liquido_item": 80.0}])
    grupos = {"SKOL PILSEN LATA 269": {1}, "CERVEJA": {1, 2, 3}, "MONDELEZ": {9}, "MATCH": set(), "PEPSI LATA 350": {5}}
    hist = pd.DataFrame([{"cliente": 10, "cod": 1, "data": date(2026, 11, 20)}])                 # Skol 269 já comprada
    r = avaliar(t, dia, grupos, hist, DIA)
    assert list(r["st"]) == [1, 0, 1, 1, 0, -1, 1, 1, 0]
    assert list(r["pr"][:4]) == ["2/1 cx", "4/5 cx", "2/2 SKUs", "R$ 350/300"]
    assert r["pr"].iloc[7] == "1 SKU(s) novo(s)"       # só a Skol 350 é nova


def test_grupos_tarefas_cria_e_preserva_edicao(tmp_path):
    arq = tmp_path / "grupos_tarefas.xlsx"
    m = atualizar_grupos(arq, {"SKOL PILSEN LATA 269": (3, "ex"), "MEGA BRANDS": (2, "ex")}, PRODS)
    assert m == {"SKOL PILSEN LATA 269": {1}, "MEGA BRANDS": set()}
    tab = pd.read_excel(arq, dtype=str).fillna("")
    assert list(tab["Origem"]) == ["automático", "PREENCHER"]
    tab.loc[tab["Alvo"] == "MEGA BRANDS", "Códigos"] = "1, 2"                                           # usuário preenche
    tab.to_excel(arq, index=False)
    m = atualizar_grupos(arq, {"SKOL PILSEN LATA 269": (3, "ex"), "MEGA BRANDS": (2, "ex"), "PEPSI LATA 350": (1, "ex")}, PRODS)
    assert m["MEGA BRANDS"] == {1, 2} and m["PEPSI LATA 350"] == {5}


def test_grupos_tarefas_preenche_linha_em_branco_quando_ha_sugestao(tmp_path):
    arq = tmp_path / "grupos_tarefas.xlsx"
    pd.DataFrame([{"Alvo": "MATCH", "Códigos": "", "Produtos": "", "Origem": "PREENCHER", "Tarefas": "2", "Exemplo": "ex"},
                  {"Alvo": "MEGA BRANDS", "Códigos": "", "Produtos": "", "Origem": "PREENCHER", "Tarefas": "1", "Exemplo": "ex"}]
                 ).to_excel(arq, index=False)
    m = atualizar_grupos(arq, {"MATCH": (2, "ex"), "MEGA BRANDS": (1, "ex")}, PRODS)
    assert m == {"MATCH": {11, 12}, "MEGA BRANDS": set()}
    tab = pd.read_excel(arq, dtype=str).fillna("")
    assert list(tab["Origem"]) == ["automático", "PREENCHER"]


def test_avaliar_guarda_evidencia_dos_pedidos():
    t = pd.DataFrame([
        tarefa("Auxilie na cobertura de 1 caixa(s) de SKOL PILSEN LATA 269.", qsol=1, qcomp=0),
        tarefa("Auxilie na venda de 300 reais de CERVEJA no mês.", qsol=300, qcomp=150),
        tarefa("Auxilie na cobertura de 1 caixa(s) de PEPSI LATA 350.", qsol=1, completa=True),
        tarefa("Auxilie na cobertura de 1 caixa(s) de SKOL PILSEN LATA 269.", pdv=11, qsol=1),
    ])
    dia = pd.DataFrame([
        {"cod_cliente": 10, "numero_pedido": "777", "cod_produto": 1, "desc_produto": "SKOL LT 269ML", "quant_venda": 2.0,
         "valor_liquido_item": 1234.5},
        {"cod_cliente": 10, "numero_pedido": "778", "cod_produto": 2, "desc_produto": "SKOL LATA 350ML", "quant_venda": 1.0,
         "valor_liquido_item": 80.0}])
    r = avaliar(t, dia, {"SKOL PILSEN LATA 269": {1}, "CERVEJA": {1, 2}, "PEPSI LATA 350": {5}}, None, DIA)
    assert r["ev"].iloc[0] == "Pedido 777: 2 cx SKOL LT 269ML (cód 1, R$ 1.234,50)"
    assert r["pedidos"].iloc[0] == "777"
    assert r["ev"].iloc[1].startswith("QTD Já Comprada na planilha: 150; Pedido 777")
    assert r["pedidos"].iloc[1] == "777, 778"
    assert r["ev"].iloc[2] == "marcada como Completa na planilha de tarefas"
    assert r["ev"].iloc[3] == "" and r["st"].iloc[3] == 0


def test_produto_ja_comprado_no_mes_nao_conta_de_novo():
    t = pd.DataFrame([
        tarefa("Auxilie o PDV a comprar 2 SKUs distintos de CERVEJA no mês.", qsol=2, qcomp=0),
        tarefa("Auxilie na cobertura de 1 caixa(s) de SKOL PILSEN LATA 269.", qsol=1, qcomp=0),
        tarefa("Auxilie na venda de 300 reais de CERVEJA no mês.", qsol=300, qcomp=150),
    ])
    dia = pd.DataFrame([
        {"cod_cliente": 10, "numero_pedido": "777", "cod_produto": 1, "desc_produto": "SKOL LT 269ML", "quant_venda": 2.0,
         "valor_liquido_item": 120.0},
        {"cod_cliente": 10, "numero_pedido": "777", "cod_produto": 2, "desc_produto": "SKOL LATA 350ML", "quant_venda": 1.0,
         "valor_liquido_item": 80.0}])
    # Skol 269 já veio num pedido do mês; a compra de hoje (data do dia) não é "antes"
    mes = pd.DataFrame([{"cliente": 10, "cod": 1, "produto": "SKOL LT 269", "data": date(2026, 12, 3)},
                        {"cliente": 10, "cod": 2, "produto": "SKOL 350", "data": DIA}])
    r = avaliar(t, dia, {"CERVEJA": {1, 2}, "SKOL PILSEN LATA 269": {1}}, None, DIA, mes)
    assert list(r["st"]) == [0, 0, 1]
    assert list(r["pr"]) == ["1/2 SKUs", "0/1 cx", "R$ 350/300"]          # R$ continua somando
    assert r["ev"].iloc[0].endswith("Não contam (já comprados no mês): SKOL LT 269ML (cód 1)")
    assert "SKOL LATA 350ML" in r["ev"].iloc[0]
