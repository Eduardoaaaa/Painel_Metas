from datetime import date

import pandas as pd

from painel.dados import ler_metas, ler_p2, ler_vendas, normalizar

CABECALHO = "Cód. setor;Desc. tipo movimento;Data entrega;Valor líquido item;Volume hectolitro"


def escrever_csv(caminho, linhas):
    caminho.write_bytes(("\n".join([CABECALHO] + linhas) + "\n").encode("latin1"))


def test_normaliza_colunas():
    assert normalizar("Cód. operação") == "cod_operacao"
    assert normalizar("Valor líquido item") == "valor_liquido_item"
    assert normalizar("Data/hora cancelamento") == "data_hora_cancelamento"


def test_valor_com_milhar(tmp_path):
    arq = tmp_path / "v.csv"
    escrever_csv(arq, ["101;VENDA;27/11/2026;1.278,00;0,04"])
    v = ler_vendas(arq)
    assert v.loc[0, "valor_liquido_item"] == 1278.0
    assert v.loc[0, "volume_hectolitro"] == 0.04
    assert v.loc[0, "data_entrega"] == date(2026, 11, 27)
    assert v.loc[0, "cod_setor"] == 101


def test_csv_em_utf8_com_bom(tmp_path):
    arq = tmp_path / "v.csv"
    texto = "\n".join([CABECALHO + ";Situação pedido", "101;VENDA;27/11/2026;1.278,00;0,04;REGISTRADO"]) + "\n"
    arq.write_bytes(texto.encode("utf-8-sig"))
    v = ler_vendas(arq)
    assert "situacao_pedido" in v.columns and "cod_setor" in v.columns
    assert v.loc[0, "valor_liquido_item"] == 1278.0


def test_linhas_vazias_ignoradas(tmp_path):
    arq = tmp_path / "v.csv"
    escrever_csv(arq, ["101;VENDA;27/11/2026;10,00;0,01", ";;;;", ""])
    assert len(ler_vendas(arq)) == 1


def test_ler_metas_blocos_laterais_p2_e_force(tmp_path):
    n = 23
    vazio = [None] * n
    titulo = [None] * n
    titulo[14], titulo[19] = "VOLUME DE NAB ZERO P2 - R$ 100,00", "VOLUME DE PEPSI P2 - R$ 100,00"
    cab = [None, "KPI", None, "COD", "NOME", "MESA", "NIVEL RN", "GERENTE", "META", "REAL",
           None, "COD", "NOME", "MESA", "META", "REAL", "P\\ PACOTE", "BATEU META?",
           None, "META", "REAL", "P\\ PACOTE", "BATEU META?"]
    l1 = [None, "CERVEJA", None, 101, "ANA  ", "MESA A", "N2", "DANIEL", 100.0, 60.0,
          None, 101, "ANA", "MESA A", 14.76, 9.12, -47, "NÃO", None, 14.67, 13.83, -7, "NÃO"]
    l2 = [None, None, None, 201, "BETO", "MESA B", "N1", "ADRIANA", 50.0, 20.0,
          None, 201, "BETO", "MESA B", 23.4, 18.72, -39, "NÃO", None, 69.09, 54.69, -120, "NÃO"]
    cab_f = cab[:10] + [None] * 13
    f1 = [None, "FORCE", None, 101, "ANA", "MESA A", None, "DANIEL", 100000, 48585] + [None] * 13
    linhas = [titulo, cab, l1, l2, vazio, cab_f, f1, vazio]
    arq = tmp_path / "metas.xlsx"
    pd.DataFrame(linhas).to_excel(arq, header=False, index=False)
    m = ler_metas(arq)
    assert sorted(m["kpi"].unique()) == ["CERVEJA", "FORCE", "NAB_ZERO", "PEPSI_P2"]
    z = m[(m.kpi == "NAB_ZERO") & (m.cod == 201)].iloc[0]
    assert z.meta == 23.4 and z.real == 18.72 and z.gerente == "Adriana" and z.mesa == "MESA B"
    p = m[(m.kpi == "PEPSI_P2") & (m.cod == 101)].iloc[0]
    assert p.meta == 14.67 and p.real == 13.83 and p.nome == "ANA"
    f = m[m.kpi == "FORCE"].iloc[0]
    assert f.meta == 100000 and f.real == 48585


def test_ler_p2(tmp_path):
    arq = tmp_path / "p2.xlsx"
    pd.DataFrame({"COD": [503, 504, 279, 9999], "Produto": ["a", "b", "c", "d"],
                  "Embal 13": ["NAB ZERO", "PEPSI P2", "BRAHMA", "SUKITA P2"]}).to_excel(arq, index=False)
    p = ler_p2(arq)
    assert dict(zip(p.cod, p.grupo)) == {503: "NAB_ZERO", 504: "PEPSI_P2"}


def test_ler_metas_tres_blocos(tmp_path):
    cab = [None, "KPI", None, "COD", "NOME", "MESA", "NIVEL RN", "GERENTE", "META", "REAL"]
    linhas = [[None] * 10]
    for kpi in ["CERVEJA", "NAB", "MKP"]:
        linhas.append(cab)
        linhas.append([None, kpi, None, 101, "GUILHERME   ", "MESA A", "NIVEL 2", "DANIEL", 100.0, 60.0])
        linhas.append([None, None, None, 201, "DONICLEI", "MESA B", "NIVEL 1", "ADRIANA", 50.0, 20.0])
        linhas.append([None] * 10)
    arq = tmp_path / "metas.xlsx"
    pd.DataFrame(linhas).to_excel(arq, header=False, index=False)
    m = ler_metas(arq)
    assert len(m) == 6
    assert sorted(m["kpi"].unique()) == ["CERVEJA", "MKP", "NAB"]
    g = m[(m.kpi == "NAB") & (m.cod == 101)].iloc[0]
    assert g.nome == "GUILHERME" and g.meta == 100.0 and g.real == 60.0 and g.mesa == "MESA A"
