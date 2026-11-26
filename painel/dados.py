"""Leitura das bases locais (vendas, produtos, metas, equipe, calendário)."""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

import pandas as pd

KPIS = ("CERVEJA", "NAB", "MKP")


def normalizar(nome: str) -> str:
    """'Cód. operação' -> 'cod_operacao'."""
    s = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "_", s.lower())
    return s.strip("_")


def _para_data(serie: pd.Series) -> pd.Series:
    return pd.to_datetime(serie, dayfirst=True, errors="coerce").dt.date


def _codificacao(caminho: str | Path) -> str:
    """O CORA/Excel às vezes salva em UTF-8 (com ou sem BOM), às vezes em latin1."""
    bruto = Path(caminho).read_bytes()
    try:
        bruto.decode("utf-8")
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "latin1"


def ler_vendas(caminho: str | Path) -> pd.DataFrame:
    v = pd.read_csv(caminho, sep=";", encoding=_codificacao(caminho), decimal=",", thousands=".",
                    dtype=str, keep_default_na=False)
    v.columns = [normalizar(c) for c in v.columns]
    v = v[v["desc_tipo_movimento"].str.strip() != ""].copy()
    for c in v.columns:
        v[c] = v[c].str.strip()
    numericas = ["valor_liquido_item", "volume_hectolitro", "quant_venda", "valor_total"]
    for c in numericas:
        if c in v.columns:
            v[c] = pd.to_numeric(v[c].str.replace(".", "", regex=False).str.replace(",", ".", regex=False),
                                 errors="coerce").fillna(0.0)
    for c in ["cod_setor", "cod_cliente", "cod_produto", "numero_pedido"]:
        if c in v.columns:
            v[c] = pd.to_numeric(v[c], errors="coerce").fillna(0).astype(int)
    v["data_entrega"] = _para_data(v["data_entrega"])
    return v.reset_index(drop=True)


def ler_produtos(caminho: str | Path) -> pd.DataFrame:
    p = pd.read_excel(caminho)
    p.columns = [normalizar(c) for c in p.columns]
    p = p.dropna(subset=["cod"])
    p["cod"] = p["cod"].astype(int)
    for c in ["nom_prod", "nome_marca", "tipo_prod"]:
        p[c] = p[c].astype("string").str.strip()
    return p[["cod", "nom_prod", "nome_marca", "tipo_prod"]].drop_duplicates("cod")


def ler_metas(caminho: str | Path) -> pd.DataFrame:
    bruto = pd.read_excel(caminho, header=None)
    linhas = []
    for i in range(len(bruto)):
        linha = bruto.iloc[i]
        col_kpi = next((j for j, x in enumerate(linha) if str(x).strip().upper() == "KPI"), None)
        if col_kpi is None:
            continue
        cab = {normalizar(x): j for j, x in enumerate(linha) if pd.notna(x)}
        kpi = None
        for k in range(i + 1, len(bruto)):
            dado = bruto.iloc[k]
            if str(dado.iloc[col_kpi]).strip().upper() == "KPI":
                break
            if pd.notna(dado.iloc[col_kpi]):
                kpi = str(dado.iloc[col_kpi]).strip().upper()
            cod = pd.to_numeric(dado.iloc[cab["cod"]], errors="coerce")
            if pd.isna(cod) or kpi not in KPIS:
                if pd.isna(cod) and k > i + 1:
                    break
                continue
            linhas.append({
                "kpi": kpi,
                "cod": int(cod),
                "nome": str(dado.iloc[cab["nome"]]).strip(),
                "mesa": str(dado.iloc[cab["mesa"]]).strip().upper(),
                "nivel": str(dado.iloc[cab["nivel_rn"]]).strip() if "nivel_rn" in cab else "",
                "gerente": str(dado.iloc[cab["gerente"]]).strip().title(),
                "meta": float(pd.to_numeric(dado.iloc[cab["meta"]], errors="coerce") or 0.0),
                "real": float(pd.to_numeric(dado.iloc[cab["real"]], errors="coerce") or 0.0)
                if "real" in cab else 0.0,
            })
    return pd.DataFrame(linhas, columns=["kpi", "cod", "nome", "mesa", "nivel", "gerente", "meta", "real"])


def ler_equipe(caminho: str | Path) -> pd.DataFrame:
    e = pd.read_excel(caminho)
    e.columns = [normalizar(c) for c in e.columns]
    e = e.dropna(subset=["setor"])
    e["setor"] = e["setor"].astype(int)
    e["mesa"] = e["mesa"].astype(str).str.strip().str.upper()
    return e[["setor", "dono", "gerente", "mesa"]]


def ler_calendario(caminho: str | Path) -> list[date]:
    c = pd.read_excel(caminho)
    c.columns = [normalizar(x) for x in c.columns]
    datas = pd.to_datetime(c["data"], dayfirst=True, errors="coerce").dropna().dt.date
    return sorted(set(datas))


def escrever_calendario(caminho: str | Path, dias: list[date]) -> None:
    pd.DataFrame({"Data": pd.to_datetime(dias)}).to_excel(caminho, index=False)
