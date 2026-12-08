from datetime import date, datetime

import pandas as pd
import pytest

from painel.calculo import (calendario_padrao, dias_restantes, itens_do_dia, montar_dados,
                            proxima_entrega, ritmo)

D27, D28, D30 = date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 30)

PRODUTOS = pd.DataFrame([
    {"cod": 1, "nom_prod": "Skol Lata", "nome_marca": "Skol", "tipo_prod": "Cerveja TT"},
    {"cod": 2, "nom_prod": "Guarana Pet", "nome_marca": "Guarana", "tipo_prod": "NAB"},
    {"cod": 3, "nom_prod": "Ype Detergente", "nome_marca": "Ype", "tipo_prod": "MKP"},
    {"cod": 4, "nom_prod": "Red Bull Lata", "nome_marca": "Red Bull", "tipo_prod": "NAB e Mkp"},
    {"cod": 5, "nom_prod": "Redbull Sugar", "nome_marca": "Redbull", "tipo_prod": "NAB"},
])

METAS = pd.DataFrame([
    {"kpi": k, "cod": s, "nome": n, "mesa": m, "nivel": "", "gerente": g, "meta": meta, "real": real}
    for s, n, m, g in [(101, "ANA", "MESA A", "Daniel"), (201, "BETO", "MESA B", "Adriana")]
    for k, meta, real in [("CERVEJA", 100.0, 60.0), ("NAB", 50.0, 20.0), ("MKP", 1000.0, 400.0)]
])

EQUIPE = pd.DataFrame([
    {"setor": 101, "dono": "Ana", "gerente": "Daniel", "mesa": "MESA A"},
    {"setor": 201, "dono": "Beto", "gerente": "Adriana", "mesa": "MESA B"},
])

DIAS_NOV = calendario_padrao(2026, 11)


def item(setor=101, produto=1, hl=1.0, rs=100.0, entrega=D27, mov="VENDA", sit="AGUARDANDO_ROTEIRIZACAO",
         cliente=10, pedido=1):
    return {"desc_tipo_movimento": mov, "situacao_pedido": sit, "data_entrega": entrega,
            "cod_setor": setor, "cod_cliente": cliente, "nome_fantasia": f"CLIENTE {cliente}",
            "numero_pedido": pedido, "cod_produto": produto, "desc_produto": f"PROD {produto}",
            "quant_venda": 1.0, "valor_liquido_item": rs, "volume_hectolitro": hl,
            "canal_origem": "BEES", "tipo_canal_origem": "B2B_APP"}


def vendas(*itens):
    return pd.DataFrame(list(itens))


def dados(*itens, dias=DIAS_NOV):
    return montar_dados(vendas(*itens), PRODUTOS, METAS, EQUIPE, dias, datetime(2026, 11, 26, 12, 0))


def test_proxima_entrega_ignora_agendados():
    v = vendas(item(hl=1.0, entrega=D27), item(hl=5.0, entrega=D30))
    assert proxima_entrega(v) == D27
    assert itens_do_dia(v, PRODUTOS)["hl_cerveja"].sum() == 1.0


def test_cancelado_e_rejeitado_fora():
    d = dados(item(hl=1.0), item(hl=2.0, sit="CANCELADO"), item(hl=3.0, sit="REJEITADO"))
    assert d["kpis"]["Cerveja"]["dia"] == 1.0
    assert {r["tipo"] for r in d["risco"]} == {"CANCELADO", "REJEITADO"}


def test_bloqueado_conta_e_vai_para_risco():
    d = dados(item(hl=1.0), item(hl=2.0, sit="BLOQUEADO", pedido=2))
    assert d["kpis"]["Cerveja"]["dia"] == 3.0
    assert [r["tipo"] for r in d["risco"]] == ["BLOQUEADO"]


def test_falta_sai_do_dia_e_vai_para_faltas():
    ok = item(hl=1.0, rs=100.0)
    falta = item(hl=0.5, rs=80.0, produto=2, pedido=1)
    falta["situacao_atend_item"] = "FALTA"
    ok["situacao_atend_item"] = "ATENDIDO"
    d = dados(ok, falta)
    assert d["kpis"]["Cerveja"]["dia"] == 1.0 and d["kpis"]["NAB"]["dia"] == 0.0
    assert d["dia"]["rs"] == 100.0
    assert len(d["faltas"]) == 1
    f = d["faltas"][0]
    assert f["produto"] == "PROD 2" and f["rs"] == 80.0 and f["hl"] == 0.5 and f["setor"] == 101
    assert f["cliente"] == "CLIENTE 10" and f["pedido"] == 1 and f["vendedor"] == "ANA"
    assert d["dia"]["faltas_rs"] == 80.0 and d["dia"]["faltas_itens"] == 1


def test_sem_coluna_de_atendimento_nao_quebra():
    d = dados(item(hl=1.0))
    assert d["faltas"] == [] and d["kpis"]["Cerveja"]["dia"] == 1.0


def test_troca_bonificacao_fora():
    d = dados(item(hl=1.0), item(hl=2.0, mov="TROCA"), item(hl=4.0, mov="BONIFICACAO"))
    assert d["kpis"]["Cerveja"]["dia"] == 1.0


@pytest.mark.parametrize("produto", [4, 5])
def test_red_bull_conta_em_nab_e_mkp(produto):
    it = itens_do_dia(vendas(item(produto=produto, hl=0.5, rs=100.0)), PRODUTOS).iloc[0]
    assert it.hl_nab == 0.5 and it.rs_mkp == 100.0 and it.hl_cerveja == 0.0


def test_categorias_basicas():
    it = itens_do_dia(vendas(item(produto=1, hl=1, rs=10), item(produto=2, hl=2, rs=20),
                             item(produto=3, hl=3, rs=30)), PRODUTOS)
    assert it.hl_cerveja.sum() == 1 and it.hl_nab.sum() == 2 and it.rs_mkp.sum() == 30


def test_projetado_pct_falta():
    d = dados(item(setor=101, hl=10.0))
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Cerveja"]
    assert ana["projetado"] == 70.0 and ana["pct"] == pytest.approx(0.70) and ana["falta"] == 30.0
    d = dados(item(setor=101, hl=60.0))
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Cerveja"]
    assert ana["falta"] == 0.0


def test_meta_zero():
    metas = METAS.copy()
    metas.loc[(metas.cod == 101) & (metas.kpi == "CERVEJA"), "meta"] = 0.0
    d = montar_dados(vendas(item()), PRODUTOS, metas, EQUIPE, DIAS_NOV, datetime(2026, 11, 26))
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Cerveja"]
    assert ana["pct"] is None


def test_ritmo_novembro_2026():
    assert len(DIAS_NOV) == 25
    assert ritmo(D27, DIAS_NOV) == pytest.approx(23 / 25)
    assert dias_restantes(D27, DIAS_NOV) == 2


def test_ritmo_com_feriado():
    dias = [d for d in DIAS_NOV if d != date(2026, 11, 20)]
    assert ritmo(D27, dias) == pytest.approx(22 / 24)


def test_necessario_por_dia():
    d = dados(item(setor=101, hl=10.0))
    # total cerveja: meta 200, real 120, dia 10 -> falta 70 em 2 dias
    assert d["kpis"]["Cerveja"]["necessario_dia"] == pytest.approx(35.0)


def test_sabado_para_segunda():
    assert proxima_entrega(vendas(item(entrega=D30), item(entrega=date(2026, 12, 1)))) == D30


def test_base_sem_validas():
    d = dados(item(sit="CANCELADO"))
    assert d["kpis"]["Cerveja"]["dia"] == 0.0
    assert d["kpis"]["Cerveja"]["projetado"] == 120.0
    assert any("sem pedidos" in a.lower() for a in d["avisos"])


def test_produto_sem_tipo_gera_aviso():
    d = dados(item(produto=999))
    assert any("999" in a for a in d["avisos"])


def test_setor_sem_meta_gera_aviso():
    d = dados(item(setor=997, hl=2.0))
    assert any("997" in a for a in d["avisos"])
    outros = next(x for x in d["vendedores"] if x["setor"] == 997)
    assert outros["kpis"]["Cerveja"]["meta"] is None
    assert d["kpis"]["Cerveja"]["dia"] == 0.0  # fora da meta não soma no KPI
    assert d["dia"]["hl"] == 2.0


def test_kpis_por_mesa():
    d = dados(item(setor=101, hl=10.0), item(setor=201, hl=4.0, cliente=11, pedido=2))
    a = d["mesas"]["MESA A"]["kpis"]["Cerveja"]
    b = d["mesas"]["MESA B"]["kpis"]["Cerveja"]
    assert a["meta"] == 100.0 and a["dia"] == 10.0 and a["projetado"] == 70.0
    assert b["dia"] == 4.0
    assert d["mesas"]["MESA A"]["dia"]["pedidos"] == 1


def test_resumo_do_dia_e_drilldown():
    d = dados(item(cliente=10, pedido=1, rs=100), item(cliente=10, pedido=1, produto=2, rs=50),
              item(cliente=11, pedido=2, rs=30))
    assert d["dia"]["rs"] == 180 and d["dia"]["pedidos"] == 2 and d["dia"]["clientes"] == 2
    assert d["dia"]["ticket"] == pytest.approx(90)
    c10 = next(c for c in d["clientes"] if c["cod"] == 10)
    assert c10["rs"] == 150 and c10["setor"] == 101
    assert len([i for i in d["itens"] if i["cliente"] == 10]) == 2
    assert d["itens"][0]["canal"] == "B2B_APP"
    assert d["proxima_entrega"] == "2026-11-27"


P2 = pd.DataFrame([{"cod": 2, "grupo": "NAB_ZERO"}, {"cod": 6, "grupo": "PEPSI_P2"}])
PROD_P2 = pd.concat([PRODUTOS, pd.DataFrame([{"cod": 6, "nom_prod": "Pepsi 2L", "nome_marca": "Pepsi",
                                               "tipo_prod": "NAB"}])], ignore_index=True)
METAS_EXTRA = pd.concat([METAS, pd.DataFrame([
    {"kpi": "NAB_ZERO", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel",
     "meta": 14.76, "real": 9.12},
    {"kpi": "PEPSI_P2", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel",
     "meta": 14.67, "real": 13.83},
    {"kpi": "FORCE", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel",
     "meta": 100000.0, "real": 48585.0},
])], ignore_index=True)


def dados_extra(*itens):
    return montar_dados(vendas(*itens), PROD_P2, METAS_EXTRA, EQUIPE, DIAS_NOV, datetime(2026, 11, 26), p2=P2)


def test_p2_soma_volume_do_dia_e_pacotes():
    d = dados_extra(item(produto=2, hl=0.24), item(produto=6, hl=0.12), item(produto=1, hl=1.0))
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]
    z, p = ana["NAB Zero P2"], ana["Pepsi P2"]
    assert z["dia"] == pytest.approx(0.24) and z["projetado"] == pytest.approx(9.36)
    assert z["falta"] == pytest.approx(5.40) and z["pacotes_falta"] == 45 and z["bateu"] is False
    assert p["dia"] == pytest.approx(0.12) and p["pacotes_falta"] == 6 and p["unidade"] == "HL"
    assert ana["NAB"]["dia"] == pytest.approx(0.36)  # P2 continua contando no NAB


def test_pacotes_arredonda_para_cima_e_bateu():
    d = dados_extra(item(produto=6, hl=0.85))
    p = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Pepsi P2"]
    assert p["bateu"] is True and p["falta"] == 0.0 and p["pacotes_falta"] == 0
    d = dados_extra(item(produto=6, hl=0.80))
    p = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Pepsi P2"]
    assert p["falta"] == pytest.approx(0.04) and p["pacotes_falta"] == 1


def test_force_mostra_so_o_real():
    d = dados_extra(item(produto=1, hl=1.0, rs=5000.0))
    f = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Force"]
    assert f["dia"] == 0.0 and f["projetado"] == 48585.0 and f["unidade"] == "pts"
    assert f["pct"] == pytest.approx(0.48585)
    assert d["kpis"]["Force"]["meta"] == 100000.0


def test_vendedor_sem_meta_extra_fica_sem_meta():
    d = dados_extra(item(setor=201, produto=1))
    beto = next(x for x in d["vendedores"] if x["setor"] == 201)["kpis"]
    assert beto["Force"]["meta"] is None and beto["Pepsi P2"]["pct"] is None


METAS_INV = pd.concat([METAS, pd.DataFrame([
    {"kpi": "DEVOLUCAO", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel",
     "meta": 0.01, "real": 0.003157, "premio": 100.0},
    {"kpi": "DEVOLUCAO", "cod": 201, "nome": "BETO", "mesa": "MESA B", "nivel": "", "gerente": "Adriana",
     "meta": 0.01, "real": 0.015211, "premio": 0.0},
    {"kpi": "CONTAS_RECEBER", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel",
     "meta": 0.005, "real": 0.010604, "premio": 0.0},
])], ignore_index=True)
GV = pd.DataFrame([
    {"kpi": "DEVOLUCAO", "mesa": "MESA A", "gerente": "Daniel", "meta": 0.01, "real": 0.002931, "premio": 150.0},
    {"kpi": "DEVOLUCAO", "mesa": "MESA B", "gerente": "Adriana", "meta": 0.01, "real": 0.005719, "premio": 150.0},
])


def dados_inv():
    return montar_dados(vendas(item()), PRODUTOS, METAS_INV, EQUIPE, DIAS_NOV, datetime(2026, 11, 26), gv=GV)


def test_inverso_vendedor_dentro_e_acima():
    d = dados_inv()
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]
    dv, cr = ana["Devolução"], ana["Contas a receber"]
    assert dv["inverso"] and dv["bateu"] is True and dv["folga"] == pytest.approx(0.006843) and dv["premio"] == 100
    assert dv["unidade"] == "%" and dv["dia"] == 0.0 and dv["dentro"] == 1 and dv["total"] == 1
    assert cr["bateu"] is False and cr["folga"] == pytest.approx(-0.005604)


def test_inverso_mesa_usa_meta_do_gv():
    d = dados_inv()
    b = d["mesas"]["MESA B"]["kpis"]["Devolução"]
    assert b["real"] == pytest.approx(0.005719) and b["bateu"] is True and b["premio"] == 150
    assert b["dentro"] == 0 and b["total"] == 1  # Beto (único da mesa B) ficou acima


def test_inverso_geral_conta_quem_ficou_dentro():
    d = dados_inv()
    g = d["kpis"]["Devolução"]
    assert g["meta"] is None and g["dentro"] == 1 and g["total"] == 2
    assert d["kpis"]["Contas a receber"]["total"] == 1


def test_inverso_sem_gv_mesa_fica_so_com_contagem():
    d = montar_dados(vendas(item()), PRODUTOS, METAS_INV, EQUIPE, DIAS_NOV, datetime(2026, 11, 26))
    a = d["mesas"]["MESA A"]["kpis"]["Devolução"]
    assert a["meta"] is None and a["dentro"] == 1 and a["total"] == 1


def test_volume_he_soma_venda_do_dia():
    prod = PRODUTOS.assign(he=[False, False, False, False, False])
    prod = pd.concat([prod, pd.DataFrame([{"cod": 9, "nom_prod": "Corona", "nome_marca": "Corona",
                                           "tipo_prod": "Cerveja TT", "he": True}])], ignore_index=True)
    metas = pd.concat([METAS, pd.DataFrame([
        {"kpi": "HE", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel", "meta": 10.0, "real": 6.0}])],
        ignore_index=True)
    d = montar_dados(vendas(item(produto=9, hl=1.5), item(produto=1, hl=2.0)), prod, metas, EQUIPE, DIAS_NOV,
                     datetime(2026, 11, 26))
    he = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Volume HE"]
    assert he["dia"] == 1.5 and he["projetado"] == 7.5 and he["unidade"] == "HL" and he["falta"] == 2.5
    assert d["kpis"]["Cerveja"]["dia"] == 3.5  # HE continua contando em Cerveja


METAS_COB = pd.concat([METAS, pd.DataFrame([
    {"kpi": "COBERTURA_MATCH", "cod": 101, "nome": "ANA", "mesa": "MESA A", "nivel": "", "gerente": "Daniel",
     "meta": 0.9, "real": 0.95, "premio": 100.0},
    {"kpi": "COBERTURA_MATCH", "cod": 201, "nome": "BETO", "mesa": "MESA B", "nivel": "", "gerente": "Adriana",
     "meta": 0.9, "real": 0.2, "premio": 0.0},
])], ignore_index=True)
GV_COB = pd.DataFrame([{"kpi": "COBERTURA_MATCH", "mesa": "MESA B", "gerente": "Adriana", "meta": 0.9, "real": 0.4,
                        "premio": 0.0}])


def test_cobertura_maior_e_melhor():
    d = montar_dados(vendas(item()), PRODUTOS, METAS_COB, EQUIPE, DIAS_NOV, datetime(2026, 11, 26), gv=GV_COB)
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)["kpis"]["Cobertura Match"]
    beto = next(x for x in d["vendedores"] if x["setor"] == 201)["kpis"]["Cobertura Match"]
    assert ana["maior"] and ana["bateu"] is True and ana["folga"] == pytest.approx(0.05) and ana["dia"] == 0.0
    assert beto["bateu"] is False and beto["folga"] == pytest.approx(-0.7)
    b = d["mesas"]["MESA B"]["kpis"]["Cobertura Match"]
    assert b["real"] == pytest.approx(0.4) and b["bateu"] is False
    g = d["kpis"]["Cobertura Match"]
    assert g["meta"] is None and g["dentro"] == 1 and g["total"] == 2


ESTOQUE = pd.DataFrame([{"cod": c, "nome": f"P{c}", "saldo": s} for c, s in [(1, 10), (2, 5), (3, 8), (4, 0), (6, 3)]])


def test_distribuicao_de_skus_total_e_mkp():
    d = montar_dados(vendas(item(produto=1), item(produto=1, pedido=2), item(produto=3), item(produto=4),
                            item(setor=201, produto=2)),
                     PRODUTOS, METAS, EQUIPE, DIAS_NOV, datetime(2026, 11, 26), estoque=ESTOQUE)
    ana = next(x for x in d["vendedores"] if x["setor"] == 101)
    # total sem MKP: Skol e Red Bull (Red Bull não é MKP puro); no MKP só Ypê
    assert ana["sku"] == {"total": 2, "mkp": 1}
    assert d["mesas"]["MESA B"]["sku"] == {"total": 1, "mkp": 0}
    assert d["sku"] == {"total": 3, "mkp": 1}
    assert d["kpis"]["MKP"]["dia"] == 200.0  # na meta de faturamento MKP o Red Bull continua (Ypê + Red Bull)
    est = {e["cod"]: e for e in d["estoque"]}
    assert est[3]["categoria"] == "MKP" and est[6]["categoria"] is None
    assert {i["cod"] for i in d["itens"]} == {1, 2, 3, 4}


def test_distribuicao_ignora_produto_fora_do_estoque():
    d = montar_dados(vendas(item(produto=1), item(produto=5)), PRODUTOS, METAS, EQUIPE, DIAS_NOV,
                     datetime(2026, 11, 26), estoque=ESTOQUE[ESTOQUE.cod != 5])
    assert d["sku"]["total"] == 1


def test_distribuicao_sem_estoque_conta_tudo():
    d = dados(item(produto=1), item(produto=5))
    assert d["sku"]["total"] == 2 and d["estoque"] == []


def test_meta_em_branco_vira_sem_meta():
    metas = METAS.assign(meta=METAS["meta"].where(METAS["kpi"] != "CERVEJA", 0.0))
    d = montar_dados(vendas(item()), PRODUTOS, metas, EQUIPE, DIAS_NOV, datetime(2026, 11, 26))
    c = d["kpis"]["Cerveja"]
    assert c["meta"] is None and c["bateu"] is None and c["dia"] == 1.0
    assert d["kpis"]["NAB"]["meta"] == 100.0


def test_venda_mkp_por_setor_e_produto():
    from painel.calculo import venda_mkp
    v = vendas(item(produto=3, rs=50.0), item(produto=4, rs=30.0, pedido=2), item(produto=3, rs=20.0, pedido=3),
               item(setor=201, produto=3, rs=200.0), item(produto=1, rs=999.0), item(setor=201, produto=4, rs=5.0, sit="CANCELADO"))
    r = venda_mkp(itens_do_dia(v, PRODUTOS))
    assert [(x["setor"], x["rs"], x["qtd"], x["skus"]) for x in r["setores"]] == [(201, 200.0, 1.0, 1), (101, 70.0, 2.0, 1)]
    ype = r["produtos"][0]
    assert ype["cod"] == 3 and ype["qtd"] == 3.0 and ype["rs"] == 270.0 and ype["setores"] == 2
    assert {x["cod"] for x in r["produtos"]} == {3}  # cerveja, cancelado e Red Bull fora


# ---------------------------------------------------------------- tarefas
from painel.calculo import dia_das_tarefas, tarefas_do_dia  # noqa: E402

D26 = date(2026, 11, 26)


def tarefa(setor=101, pdv=10, cat="Cerveja", completa=False, visita=D26):
    return {"visita": visita, "pdv": pdv, "setor": setor, "categoria": cat, "completa": completa}


def test_tarefa_feita_pelo_pedido_do_dia_na_categoria():
    t = pd.DataFrame([tarefa(cat="Cerveja"), tarefa(cat="NAB"), tarefa(cat="MKP"), tarefa(cat="Outras"),
                      tarefa(pdv=11, cat="Cerveja"), tarefa(pdv=12, cat="NAB", completa=True)])
    hoje, ontem = item(produto=1, cliente=10), item(produto=3, cliente=11)
    hoje["data_entrada"], ontem["data_entrada"] = "26/11/2026 10:00", "25/11/2026 17:00"
    r = tarefas_do_dia(t, vendas(hoje, ontem), PRODUTOS, D26)
    feitas = {(x["c"], x["k"]): (x["f"], x["t"]) for x in r["linhas"]}
    assert feitas[(10, "Cerveja")] == (1, 1) and feitas[(10, "Outras")] == (1, 1)
    assert feitas[(10, "NAB")] == (0, 1) and feitas[(10, "MKP")] == (0, 1)
    assert feitas[(11, "Cerveja")] == (0, 1)      # pedido lançado em outro dia não conta
    assert feitas[(12, "NAB")] == (1, 1)          # completa na planilha
    assert r["dia"] == "2026-11-26"
    assert next(x for x in r["linhas"] if x["c"] == 10)["n"] == "CLIENTE 10"


def test_tarefa_red_bull_vale_para_nab_e_mkp_e_cancelado_nao_conta():
    t = pd.DataFrame([tarefa(cat="NAB"), tarefa(cat="MKP"), tarefa(pdv=11, cat="NAB")])
    rb, canc = item(produto=4, cliente=10), item(produto=2, cliente=11, sit="CANCELADO")
    rb["data_entrada"] = canc["data_entrada"] = "26/11/2026 09:00"
    r = tarefas_do_dia(t, vendas(rb, canc), PRODUTOS, D26)
    assert sum(x["f"] for x in r["linhas"]) == 2 and not next(x for x in r["linhas"] if x["c"] == 11)["p"]


def test_dia_das_tarefas_usa_o_ultimo_ate_a_base():
    t = pd.DataFrame([tarefa(visita=date(2026, 11, 24)), tarefa(visita=date(2026, 11, 25)),
                      tarefa(visita=date(2026, 11, 27))])
    assert dia_das_tarefas(t, D26) == date(2026, 11, 25)
    assert dia_das_tarefas(None, D26) is None


def test_montar_dados_tarefas_so_dos_setores_do_painel():
    t = pd.DataFrame([tarefa(setor=101), tarefa(setor=201, pdv=20), tarefa(setor=999, pdv=30)])
    d = montar_dados(vendas(item()), PRODUTOS, METAS, EQUIPE, DIAS_NOV, datetime(2026, 11, 26, 12), tarefas=t)
    assert {x["s"] for x in d["tarefas"]["linhas"]} == {101, 201}
    assert dados(item())["tarefas"] is None
