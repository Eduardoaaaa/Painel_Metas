from datetime import date

import pandas as pd

import pytest

from painel.dados import ler_metas, ler_metas_gv, ler_p2, ler_vendas, normalizar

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


def _metas_dev_contas(tmp_path):
    """Planilha no formato real: bloco de vendedores (título na linha 0, cabeçalho com KPI na linha 1)
    e bloco dos GVs mais abaixo (título + cabeçalho sem KPI)."""
    n = 33
    linhas = [[None] * n for _ in range(10)]
    linhas[0][24], linhas[0][29] = "DEVOLUÇÃO - R$ 100,00", "CONTAS A RECEBER - R$ 200,00"
    cab = [None, "KPI", None, "COD", "NOME", "MESA", "NIVEL RN", "GERENTE", "META", "REAL"] + [None] * 23
    cab[11:14] = ["COD", "NOME", "MESA"]
    cab[24:28] = ["META", "REAL", "BATEU META?", "GANHOU?"]
    cab[29:33] = ["META", "REAL", "BATEU META?", "GANHOU?"]
    linhas[1] = cab
    for k, (cod, nome, mesa, ger, dv, cr, pd_, pc) in enumerate([
            (101, "ANA", "MESA A", "DANIEL", 0.003157, 0.010604, 100, 0),
            (201, "BETO", "MESA B", "ADRIANA", 0.015211, 0.002509, 0, 200)]):
        r = [None] * n
        r[1] = "CERVEJA" if k == 0 else None
        r[3:10] = [cod, nome, mesa, "N1", ger, 100.0, 50.0]
        r[11:14] = [cod, nome, mesa]
        r[24:28] = [0.01, dv, "SIM" if dv <= 0.01 else "NÃO", pd_]
        r[29:33] = [0.005, cr, "SIM" if cr <= 0.005 else "NÃO", pc]
        linhas[2 + k] = r
    linhas[6][14], linhas[6][19] = "DEVOLUÇÃO - R$ 150,00", "CONTAS A RECEBER - R$ 200,00"
    linhas[7][11:23] = ["COD", "NOME", "MESA", "META", "REAL", "BATEU META?", "GANHOU?", None,
                        "META", "REAL", "BATEU META?", "GANHOU?"]
    linhas[8][11:23] = [1, "DANIEL", "MESA A", 0.01, 0.002931, "SIM", 150, None, 0.005, 0.008858, "NÃO", 0]
    linhas[9][11:23] = [2, "ADRIANA", "MESA B", 0.01, 0.005719, "SIM", 150, None, 0.005, 0.00914, "NÃO", 0]
    arq = tmp_path / "metas.xlsx"
    pd.DataFrame(linhas).to_excel(arq, header=False, index=False)
    return arq


def test_ler_metas_devolucao_e_contas_por_vendedor(tmp_path):
    m = ler_metas(_metas_dev_contas(tmp_path))
    d = m[(m.kpi == "DEVOLUCAO") & (m.cod == 101)].iloc[0]
    assert d.meta == 0.01 and d.real == pytest.approx(0.003157) and d.premio == 100 and d.gerente == "Daniel"
    c = m[(m.kpi == "CONTAS_RECEBER") & (m.cod == 201)].iloc[0]
    assert c.meta == 0.005 and c.real == pytest.approx(0.002509) and c.premio == 200
    assert set(m.cod) == {101, 201}  # GVs não viram vendedores


def test_ler_metas_gv(tmp_path):
    g = ler_metas_gv(_metas_dev_contas(tmp_path))
    a = g[(g.kpi == "DEVOLUCAO") & (g.mesa == "MESA A")].iloc[0]
    assert a.gerente == "Daniel" and a.meta == 0.01 and a.real == pytest.approx(0.002931) and a.premio == 150
    b = g[(g.kpi == "CONTAS_RECEBER") & (g.mesa == "MESA B")].iloc[0]
    assert b.meta == 0.005 and b.real == pytest.approx(0.00914) and b.premio == 0
    assert len(g) == 4


def test_kpi_lateral_titulos_novos():
    from painel.dados import _kpi_lateral
    assert _kpi_lateral("VOLUME HE - R$ 100") == "HE"
    assert _kpi_lateral("COBERTURA MATCH - R$ 100") == "COBERTURA_MATCH"
    assert _kpi_lateral("VOLUME DE NAB ZERO P2 - R$ 100,00") == "NAB_ZERO"
    assert _kpi_lateral("CHEQUES") is None  # "HE" só como palavra solta


def test_ler_produtos_coluna_he(tmp_path):
    from painel.dados import ler_produtos
    arq = tmp_path / "p.xlsx"
    pd.DataFrame([{"Cod": 1, "Nom_Prod": "Corona", "Nome Marca": "Corona", "Tipo Prod": "Cerveja TT", "HE ?": "HE"},
                  {"Cod": 2, "Nom_Prod": "Skol", "Nome Marca": "Skol", "Tipo Prod": "Cerveja TT", "HE ?": None}]
                 ).to_excel(arq, index=False)
    p = ler_produtos(arq).set_index("cod")
    assert bool(p.loc[1, "he"]) and not bool(p.loc[2, "he"])


def test_ler_produtos_sem_coluna_he(tmp_path):
    from painel.dados import ler_produtos
    arq = tmp_path / "p.xlsx"
    pd.DataFrame([{"Cod": 1, "Nom_Prod": "Skol", "Nome Marca": "Skol", "Tipo Prod": "Cerveja TT"}]).to_excel(arq, index=False)
    assert not ler_produtos(arq)["he"].any()


def test_ler_estoque(tmp_path):
    from painel.dados import ler_estoque
    arq = tmp_path / "estoque_dia.csv"
    arq.write_bytes(("CodigoProduto;DescricaoProduto;UnidadeMedida;GradeEstoque;GradeCadastrada;Reserva;Saida;SaldoDisponivel\n"
                     "347;SUKITA PET 1L;Caixa;1;307;0;12;295\n1164;SUKITA UVA LATA;Caixa;1;572;572;0;0\n").encode("utf-8-sig"))
    e = ler_estoque(arq)
    assert list(e.cod) == [347, 1164] and e.saldo.tolist() == [295, 0] and e.nome[0] == "SUKITA PET 1L"


def test_ler_tarefas(tmp_path):
    from painel.dados import ler_tarefas
    arq = tmp_path / "tarefas.xlsx"
    pd.DataFrame([
        ["Dez/26", "2026-12-08", "123", 1, 105, "BEER", "x", "0"],
        ["Dez/26", "2026-12-08", "124", 2, 201, "MKTPLACE", "x", "1"],
        ["Dez/26", "2026-12-08", "125", 2, 201, None, "[GANHE 1000 PONTOS] 5 SKUs DISTINTOS DE CERVEJA", "0"],
        ["Dez/26", "2026-12-08", "126", 2, 201, None, "Outra coisa", "0"],
        [None, None, None, None, None, None, None, None],
    ], columns=["Mês/ Ano", "Data Visita", "Pdv", "GV", "Setor", "Categoria", "Texto da Tarefa", "Completa"]
    ).to_excel(arq, index=False)
    t = ler_tarefas(arq)
    assert list(t["categoria"]) == ["Cerveja", "MKP", "Cerveja", "Outras"]
    assert list(t["completa"]) == [False, True, False, False]
    assert list(t["pdv"]) == [123, 124, 125, 126] and t["visita"].iloc[0].isoformat() == "2026-12-08"
