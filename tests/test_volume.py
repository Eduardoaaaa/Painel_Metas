import pandas as pd
import pytest

from painel.dados import completar_volume, ler_fatores


def test_volume_so_do_item_aguardando_alocacao():
    v = pd.DataFrame([(1, 10.0, "12", 0.0, "AGUARDANDO_ALOCACAO"), (1, 6.0, "1", 0.0, "AGUARDANDO_ALOCACAO"),
                      (1, 2.0, "12", 0.5, "ATENDIDO"), (1, 1.0, "1", 0.0, "ATENDIDO"), (9, 1.0, "6", 0.0, "AGUARDANDO_ALOCACAO")],
                     columns=["cod_produto", "quant_venda", "fator_conversao_pedido", "volume_hectolitro", "situacao_atend_item"])
    novo, faltam = completar_volume(v, {1: 0.072})
    assert novo["volume_hectolitro"].tolist() == pytest.approx([0.72, 0.036, 0.5, 0.0, 0.0])  # 6 garrafas = meia caixa
    assert faltam == 1


def test_ler_fatores(tmp_path):
    arq = tmp_path / "f.csv"
    arq.write_text("Código;Descrição;Fator Hecto;Peso kg\n982;SKOL 600ML;0,072;20,1\n", encoding="latin1")
    assert ler_fatores(arq) == {982: 0.072}
