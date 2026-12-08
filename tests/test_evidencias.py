from datetime import date, datetime

import pandas as pd

from painel import evidencias

DIA, ONTEM = date(2026, 12, 8), date(2026, 12, 7)


def avaliadas(dia, feitas):
    rows = [{"visita": dia, "pdv": 10 + i, "setor": 101, "categoria": "Cerveja", "completa": False, "validada": i == 0,
             "texto": f"Tarefa {i}", "qsol": 1, "qcomp": 0, "pontos": 50.0, "tipo_tarefa": "MONTHLY_PRODUCT_COVERAGE",
             "id_task": "01", "st": 1 if i < feitas else 0, "pr": "1/1 cx", "ev": f"Pedido {i}: 1 cx X", "pedidos": str(i)}
            for i in range(3)]
    return pd.DataFrame(rows)


def test_registra_so_as_feitas_e_refaz_o_dia(tmp_path):
    vend, cli = {101: "GUILHERME"}, {10: "BAR DO ZE"}
    evidencias.registrar(tmp_path, avaliadas(ONTEM, 1), vend, cli, datetime(2026, 12, 7, 18))
    arq, novas = evidencias.registrar(tmp_path, avaliadas(DIA, 2), vend, cli, datetime(2026, 12, 8, 10))
    assert arq.name == "evidencias_tarefas_2026-12.xlsx" and len(novas) == 2
    # rodou de novo no mesmo dia: as linhas do dia são trocadas, não duplicadas; o dia anterior fica
    evidencias.registrar(tmp_path, avaliadas(DIA, 3), vend, cli, datetime(2026, 12, 8, 15))
    tab = pd.read_excel(arq, sheet_name="Evidências", dtype={"Pedido(s)": str})
    assert list(tab["Data visita"]) == ["07/12/2026", "08/12/2026", "08/12/2026", "08/12/2026"]
    assert list(tab["Situação na planilha"][:2]) == ["Validada", "Validada"]
    assert tab["Situação na planilha"].iloc[2] == "Em aberto na planilha"
    assert tab["Cliente"].iloc[0] == "BAR DO ZE" and tab["Tipo"].iloc[0] == "Mensal"
    res = pd.read_excel(arq, sheet_name="Resumo por vendedor")
    assert res["Tarefas"].iloc[0] == 4 and res["Pontos"].iloc[0] == 200
    dias = pd.read_excel(arq, sheet_name="Pontos por dia")
    assert list(dias.columns[-2:]) == ["07/12", "08/12"]


def test_sem_tarefas_nao_grava(tmp_path):
    assert evidencias.registrar(tmp_path, None, {}, {}) is None
    assert not list(tmp_path.iterdir())
