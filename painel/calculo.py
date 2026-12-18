"""Regras de negócio do painel (spec §4)."""
from __future__ import annotations

import calendar
import math
from datetime import date, datetime

import pandas as pd

KPI_NOMES = {"CERVEJA": "Cerveja", "NAB": "NAB", "MKP": "MKP",
             "FORCE": "Force", "NAB_ZERO": "NAB Zero P2", "PEPSI_P2": "Pepsi P2",
             "HE": "Volume HE",
             "DEVOLUCAO": "Devolução", "CONTAS_RECEBER": "Contas a receber", "COBERTURA_MATCH": "Cobertura Match"}
# Force não tem coluna: mostra só o REAL da planilha (sem venda do dia)
KPI_COLUNA = {"Cerveja": "hl_cerveja", "NAB": "hl_nab", "MKP": "rs_mkp", "Force": None,
              "NAB Zero P2": "hl_nab_zero", "Pepsi P2": "hl_pepsi_p2",
              "Volume HE": "hl_he", "Devolução": None, "Contas a receber": None, "Cobertura Match": None}
KPI_UNIDADE = {"Cerveja": "HL", "NAB": "HL", "MKP": "R$", "Force": "pts", "NAB Zero P2": "HL", "Pepsi P2": "HL",
               "Volume HE": "HL", "Devolução": "%", "Contas a receber": "%", "Cobertura Match": "%"}
# metas em % só com o real da planilha; total da mesa = linha do GV. "Inversos" no código por
# histórico: Devolução e Contas a receber são teto (menor é melhor); Cobertura Match é piso (maior é melhor)
KPIS_INVERSOS = {"Devolução", "Contas a receber", "Cobertura Match"}
KPIS_MAIOR_MELHOR = {"Cobertura Match"}
HL_POR_PACOTE = 0.12  # caixa C/6 de 2L
KPIS_P2 = {"NAB Zero P2", "Pepsi P2"}
FORA = {"CANCELADO", "REJEITADO"}
RISCO = {"BLOQUEADO", "CANCELADO", "REJEITADO"}
MARCAS_RED_BULL = {"red bull", "redbull"}


# ---------------------------------------------------------------- calendário
def calendario_padrao(ano: int, mes: int) -> list[date]:
    """Segunda a sexta do mês (modelo inicial do calendario.xlsx). Sem entrega no sábado desde 19/12/2026."""
    _, ultimo = calendar.monthrange(ano, mes)
    return [date(ano, mes, d) for d in range(1, ultimo + 1) if date(ano, mes, d).weekday() < 5]


def ritmo(prox: date, dias: list[date]) -> float:
    if not dias:
        return 0.0
    return sum(1 for d in dias if d <= prox) / len(dias)


def dias_restantes(prox: date, dias: list[date]) -> int:
    return sum(1 for d in dias if d > prox)


# ---------------------------------------------------------------- itens
def _vendas(vendas: pd.DataFrame) -> pd.DataFrame:
    return vendas[vendas["desc_tipo_movimento"].str.upper() == "VENDA"]


def _eh_falta(v: pd.DataFrame) -> pd.Series:
    if "situacao_atend_item" not in v.columns:
        return pd.Series(False, index=v.index)
    return v["situacao_atend_item"].fillna("").str.upper() == "FALTA"


def _validas(vendas: pd.DataFrame) -> pd.DataFrame:
    """Vendas que vão ser entregues: sem cancelado/rejeitado e sem item em FALTA."""
    v = _vendas(vendas)
    return v[~v["situacao_pedido"].str.upper().isin(FORA) & ~_eh_falta(v)]


def ajustar_entregas(vendas: pd.DataFrame, dias: list[date]) -> tuple[pd.DataFrame, dict[date, date]]:
    """Pedido marcado para dia sem entrega no calendário passa para o próximo dia de entrega (sábado -> segunda).
    Data antes do primeiro ou depois do último dia do calendário fica como está. Devolve também o que mudou."""
    if not dias:
        return vendas, {}
    validos, muda = set(dias), {}
    for d in vendas["data_entrega"].dropna().unique():
        if d not in validos and min(dias) < d < max(dias):
            muda[d] = min(x for x in dias if x > d)
    if not muda:
        return vendas, {}
    return vendas.assign(data_entrega=vendas["data_entrega"].map(lambda d: muda.get(d, d))), muda


def proxima_entrega(vendas: pd.DataFrame) -> date | None:
    v = _validas(vendas)
    datas = v["data_entrega"].dropna()
    return min(datas) if len(datas) else None


def _classificar(df: pd.DataFrame, produtos: pd.DataFrame, p2: pd.DataFrame | None = None) -> pd.DataFrame:
    m = df.merge(produtos, how="left", left_on="cod_produto", right_on="cod")
    grupo_p2 = m["cod_produto"].map(dict(zip(p2["cod"], p2["grupo"]))) if p2 is not None and len(p2)         else pd.Series(None, index=m.index, dtype=object)
    tipo = m["tipo_prod"].fillna("").str.strip().str.lower()
    marca = m["nome_marca"].fillna("").str.strip().str.lower()
    m["red_bull"] = (tipo == "nab e mkp") | marca.isin(MARCAS_RED_BULL)
    cerveja = tipo.str.startswith("cerveja")
    nab = (tipo == "nab") | m["red_bull"]
    mkp = (tipo == "mkp") | m["red_bull"]
    hl = m["volume_hectolitro"].astype(float)
    rs = m["valor_liquido_item"].astype(float)
    m["hl_cerveja"] = hl.where(cerveja, 0.0)
    m["hl_nab"] = hl.where(nab, 0.0)
    m["rs_mkp"] = rs.where(mkp, 0.0)
    m["hl_nab_zero"] = hl.where(grupo_p2 == "NAB_ZERO", 0.0)
    m["hl_pepsi_p2"] = hl.where(grupo_p2 == "PEPSI_P2", 0.0)
    he = m["he"].astype("boolean").fillna(False).astype(bool) if "he" in m.columns \
        else pd.Series(False, index=m.index)
    m["hl_he"] = hl.where(he, 0.0)
    m["categoria"] = None
    m.loc[cerveja, "categoria"] = "Cerveja"
    m.loc[tipo == "nab", "categoria"] = "NAB"
    m.loc[tipo == "mkp", "categoria"] = "MKP"
    m.loc[m["red_bull"], "categoria"] = "NAB e MKP"
    m["marca"] = m["nome_marca"].fillna("Sem cadastro")
    return m


def itens_do_dia(vendas: pd.DataFrame, produtos: pd.DataFrame, p2: pd.DataFrame | None = None,
                 prox: date | None = None) -> pd.DataFrame:
    """prox: data da próxima entrega já conhecida (recortes por usuário usam a da base inteira)."""
    prox = prox or proxima_entrega(vendas)
    v = _validas(vendas)
    v = v[v["data_entrega"] == prox] if prox else v.iloc[0:0]
    return _classificar(v, produtos, p2)


# ---------------------------------------------------------------- KPIs
def _kpi(nome: str, meta: float | None, real: float | None, dia: float, restantes: int) -> dict:
    if KPI_COLUNA[nome] is None:
        dia = 0.0
    if meta is None or meta <= 0:  # meta em branco na planilha (lida como 0) = sem meta
        return {"meta": None, "real": None, "dia": dia, "projetado": None, "pct": None,
                "falta": None, "necessario_dia": None, "unidade": KPI_UNIDADE[nome],
                "bateu": None, "pacotes_falta": None}
    projetado = (real or 0.0) + dia
    falta = max(meta - projetado, 0.0)
    if falta < 1e-9:
        falta = 0.0
    return {"meta": meta, "real": real, "dia": dia, "projetado": projetado,
            "pct": projetado / meta if meta else None, "falta": falta,
            "necessario_dia": falta / restantes if restantes else None,
            "unidade": KPI_UNIDADE[nome], "bateu": projetado >= meta - 1e-9,
            "pacotes_falta": math.ceil(falta / HL_POR_PACOTE - 1e-9) if nome in KPIS_P2 else None}


def _dia(itens: pd.DataFrame, nome: str) -> float:
    col = KPI_COLUNA[nome]
    return float(itens[col].sum()) if col and col in itens.columns else 0.0


def _resumo_dia(itens: pd.DataFrame) -> dict:
    rs = float(itens["valor_liquido_item"].sum())
    pedidos = int(itens["numero_pedido"].nunique())
    return {"rs": rs, "hl": float(itens["volume_hectolitro"].sum()), "pedidos": pedidos,
            "clientes": int(itens["cod_cliente"].nunique()), "ticket": rs / pedidos if pedidos else 0.0}


def _num_ou_none(v):
    return None if v is None or pd.isna(v) else float(v)


def _bateu_pct(meta, real, maior: bool) -> bool:
    return real >= meta - 1e-12 if maior else real <= meta + 1e-12


def _kpi_inverso(meta: float | None, real: float | None, premio, dentro: int, total: int,
                 maior: bool = False) -> dict:
    """Meta em %. Teto (maior=False): bate quem fica com real <= meta. Piso (maior=True): real >= meta.
    folga > 0 = do lado bom da meta; < 0 = do lado ruim (acima do teto / abaixo do piso)."""
    bateu = None if meta is None or real is None else _bateu_pct(meta, real, maior)
    folga = None if bateu is None else (real - meta if maior else meta - real)
    return {"inverso": True, "maior": maior, "unidade": "%", "meta": meta, "real": real, "dia": 0.0,
            "projetado": real, "pct": None, "bateu": bateu, "folga": folga,
            "premio": _num_ou_none(premio), "dentro": dentro, "total": total,
            "falta": None, "necessario_dia": None, "pacotes_falta": None}


def _kpis_grupo(metas: pd.DataFrame, itens: pd.DataFrame, restantes: int, gv: pd.DataFrame | None = None,
                grupo: bool = False) -> dict:
    """gv: metas do gerente da mesa (Devolução/Contas a receber), quando o grupo é uma mesa."""
    out = {}
    for kpi_planilha, nome in KPI_NOMES.items():
        m = metas[metas["kpi"] == kpi_planilha]
        if nome in KPIS_INVERSOS:
            maior = nome in KPIS_MAIOR_MELHOR
            dentro = int(sum(_bateu_pct(a, b, maior) for a, b in zip(m["meta"], m["real"])))
            g = gv[gv["kpi"] == kpi_planilha] if gv is not None and len(gv) else None
            if g is not None and len(g):
                r = g.iloc[0]
                out[nome] = _kpi_inverso(float(r["meta"]), float(r["real"]), r.get("premio"), dentro, len(m), maior)
            elif len(m) == 1 and not grupo:  # vendedor individual
                r = m.iloc[0]
                out[nome] = _kpi_inverso(float(r["meta"]), float(r["real"]), r.get("premio"), dentro, 1, maior)
            else:
                out[nome] = _kpi_inverso(None, None, None, dentro, len(m), maior)
            continue
        if not len(m):
            out[nome] = _kpi(nome, None, None, _dia(itens, nome), restantes)
            continue
        out[nome] = _kpi(nome, float(m["meta"].sum()), float(m["real"].sum()), _dia(itens, nome), restantes)
    return out


# ---------------------------------------------------------------- distribuição de SKUs
# distribuição e venda MKP do dia: só MKP puro. Red Bull ("NAB e MKP") fica de fora aqui,
# mas continua somando na meta de faturamento MKP (rs_mkp).
CATEGORIAS_MKP = {"MKP"}


def _categoria_produto(produtos: pd.DataFrame) -> dict:
    m = _classificar(pd.DataFrame({"cod_produto": produtos["cod"], "volume_hectolitro": 0.0,
                                   "valor_liquido_item": 0.0}), produtos)
    return dict(zip(m["cod_produto"], m["categoria"]))


def distribuicao(itens: pd.DataFrame, liberados: set | None = None) -> dict:
    """SKUs diferentes vendidos: total (sem os produtos MKP, que têm a distribuição própria) e só MKP.
    Com estoque, conta só os produtos liberados."""
    it = itens if liberados is None else itens[itens["cod_produto"].isin(liberados)]
    e_mkp = it["categoria"].isin(CATEGORIAS_MKP)
    return {"total": int(it.loc[~e_mkp, "cod_produto"].nunique()),
            "mkp": int(it.loc[e_mkp, "cod_produto"].nunique())}


def dia_das_tarefas(tarefas: pd.DataFrame | None, ref: date) -> date | None:
    """Dia da visita a mostrar: o da base de vendas; sem tarefa nesse dia, o último antes dele."""
    if tarefas is None or not len(tarefas):
        return None
    datas = sorted(d for d in tarefas["visita"].unique() if d <= ref)
    return datas[-1] if datas else None


def vendas_lancadas_no_dia(vendas: pd.DataFrame, dia: date) -> pd.DataFrame:
    """Pedidos válidos (sem cancelado/rejeitado/falta) lançados no dia (data_entrada)."""
    v = _validas(vendas)
    if "data_entrada" not in v.columns:
        return v.iloc[0:0]
    return v[_para_data_br(v["data_entrada"]) == dia]


def tarefas_do_dia(avaliadas: pd.DataFrame | None, vendas: pd.DataFrame) -> dict | None:
    """Formata as tarefas já avaliadas (painel/tarefas.py) para a página.
    Cada linha: s setor, c PDV, k categoria, i texto (índice em textos), f feita, t avaliada (0 = sem regra),
    p cliente com pedido no dia, g progresso, o pontos da tarefa, e evidência (só nas feitas)."""
    if avaliadas is None or not len(avaliadas):
        return None
    dia = avaliadas["visita"].iloc[0]
    textos = sorted(set(avaliadas["texto"]))
    idx = {t: i for i, t in enumerate(textos)}
    compraram = set(vendas_lancadas_no_dia(vendas, dia)["cod_cliente"].astype(int))
    nomes_base = dict(zip(vendas["cod_cliente"].astype(int), vendas["nome_fantasia"])) if "nome_fantasia" in vendas.columns else {}
    linhas = [{"s": int(r.setor), "c": int(r.pdv), "k": r.categoria, "i": idx[r.texto], "f": int(r.st == 1),
               "t": int(r.st >= 0), "p": int(r.pdv) in compraram, "g": r.pr,
               "o": int(round(float(getattr(r, "pontos", 0) or 0))),
               **({"e": r.ev} if r.st == 1 and getattr(r, "ev", "") else {})}
              for r in avaliadas.itertuples(index=False)]
    nomes = {str(c): nomes_base[c] for c in {x["c"] for x in linhas} if c in nomes_base}
    return {"dia": dia.isoformat(), "textos": textos, "linhas": linhas, "nomes": nomes}


def _para_data_br(serie: pd.Series) -> pd.Series:
    return pd.to_datetime(serie, dayfirst=True, errors="coerce").dt.date


def venda_mkp(itens: pd.DataFrame) -> dict:
    """Venda do dia de MKP (sem Red Bull): ranking de setores por R$ e produtos com quantidade."""
    m = itens[itens["categoria"].isin(CATEGORIAS_MKP)]
    if not len(m):
        return {"setores": [], "produtos": []}
    s = m.groupby("cod_setor", as_index=False).agg(rs=("valor_liquido_item", "sum"), qtd=("quant_venda", "sum"),
                                                   skus=("cod_produto", "nunique"))
    p = m.groupby(["cod_produto", "desc_produto"], as_index=False).agg(
        qtd=("quant_venda", "sum"), rs=("valor_liquido_item", "sum"), setores=("cod_setor", "nunique"))
    return {"setores": [{"setor": int(r.cod_setor), "rs": float(r.rs), "qtd": float(r.qtd), "skus": int(r.skus)}
                        for r in s.sort_values("rs", ascending=False).itertuples(index=False)],
            "produtos": [{"cod": int(r.cod_produto), "produto": r.desc_produto, "qtd": float(r.qtd), "rs": float(r.rs),
                          "setores": int(r.setores)}
                         for r in p.sort_values("rs", ascending=False).itertuples(index=False)]}


def montar_dados(vendas: pd.DataFrame, produtos: pd.DataFrame, metas: pd.DataFrame,
                 equipe: pd.DataFrame, dias: list[date], atualizado_em: datetime,
                 p2: pd.DataFrame | None = None, gv: pd.DataFrame | None = None,
                 estoque: pd.DataFrame | None = None, prox: date | None = None,
                 tarefas: pd.DataFrame | None = None) -> dict:
    avisos: list[str] = []
    prox = prox or proxima_entrega(vendas)
    itens = itens_do_dia(vendas, produtos, p2, prox)
    if prox is None:
        avisos.append("Base sem pedidos para a próxima entrega: venda do dia considerada zero.")
        ref = max(dias) if dias else date.today()
    else:
        ref = prox
        if dias and prox not in dias:
            avisos.append(f"A próxima entrega ({prox:%d/%m/%Y}) não está no calendario.xlsx.")
    restantes = dias_restantes(ref, dias)

    sem_tipo = sorted(set(itens.loc[itens["categoria"].isna(), "cod_produto"]))
    if sem_tipo:
        avisos.append("Produtos sem tipo na base_produtos (fora das metas): "
                      + ", ".join(str(c) for c in sem_tipo))

    setores_meta = set(metas["cod"])
    setores_dia = set(itens["cod_setor"])
    sem_meta = sorted(setores_dia - setores_meta)
    if sem_meta:
        avisos.append("Setores sem meta (aparecem como Outros): " + ", ".join(str(s) for s in sem_meta))

    itens_meta = itens[itens["cod_setor"].isin(setores_meta)]

    # estoque do dia: produtos liberados para venda
    lista_estoque, liberados = [], None
    if estoque is not None:
        cat = _categoria_produto(produtos)
        liberados = set(estoque["cod"])
        lista_estoque = [{"cod": int(r.cod), "nome": r.nome, "saldo": float(r.saldo),
                          "categoria": cat.get(int(r.cod))} for r in estoque.itertuples(index=False)]
        sem_cad = sorted(c for c in liberados if cat.get(c) is None)
        if sem_cad:
            avisos.append("Produtos do estoque_dia sem tipo na base_produtos (contam só no total de SKUs): "
                          + ", ".join(str(c) for c in sem_cad))

    # vendedores
    vendedores = []
    info_equipe = equipe.set_index("setor").to_dict("index") if len(equipe) else {}
    for setor in sorted(setores_meta | setores_dia):
        m = metas[metas["cod"] == setor]
        it = itens[itens["cod_setor"] == setor]
        if len(m):
            nome, mesa, gerente = m.iloc[0]["nome"], m.iloc[0]["mesa"], m.iloc[0]["gerente"]
            kpis = _kpis_grupo(m, it, restantes)
        else:
            e = info_equipe.get(setor)
            nome = str(e["dono"]) if e else "Outros"
            mesa = str(e["mesa"]) if e else "OUTROS"
            gerente = str(e["gerente"]) if e else "—"
            kpis = {n: (_kpi_inverso(None, None, None, 0, 0, n in KPIS_MAIOR_MELHOR) if n in KPIS_INVERSOS
                        else _kpi(n, None, None, _dia(it, n), restantes)) for n in KPI_UNIDADE}
        vendedores.append({"setor": int(setor), "nome": nome, "mesa": mesa, "gerente": gerente,
                           "kpis": kpis, "dia": _resumo_dia(it), "sku": distribuicao(it, liberados)})

    mesas = {}
    for mesa in sorted(metas["mesa"].unique()):
        mm = metas[metas["mesa"] == mesa]
        it = itens[itens["cod_setor"].isin(set(mm["cod"]))]
        gv_mesa = gv[gv["mesa"] == mesa] if gv is not None and len(gv) else None
        mesas[mesa] = {"gerente": mm.iloc[0]["gerente"], "kpis": _kpis_grupo(mm, it, restantes, gv_mesa, grupo=True),
                       "dia": _resumo_dia(it), "sku": distribuicao(it, liberados)}

    clientes = []
    if len(itens):
        g = itens.groupby(["cod_setor", "cod_cliente", "nome_fantasia"], as_index=False).agg(
            rs=("valor_liquido_item", "sum"), hl=("volume_hectolitro", "sum"),
            pedidos=("numero_pedido", "nunique"), hl_cerveja=("hl_cerveja", "sum"),
            hl_nab=("hl_nab", "sum"), rs_mkp=("rs_mkp", "sum"))
        for r in g.itertuples(index=False):
            clientes.append({"setor": int(r.cod_setor), "cod": int(r.cod_cliente), "nome": r.nome_fantasia,
                             "rs": float(r.rs), "hl": float(r.hl), "pedidos": int(r.pedidos),
                             "hl_cerveja": float(r.hl_cerveja), "hl_nab": float(r.hl_nab),
                             "rs_mkp": float(r.rs_mkp)})

    col_canal = "tipo_canal_origem" if "tipo_canal_origem" in itens.columns else "canal_origem"
    lista_itens = [{"setor": int(r.cod_setor), "cliente": int(r.cod_cliente), "pedido": int(r.numero_pedido),
                    "cod": int(r.cod_produto), "produto": r.desc_produto, "marca": r.marca, "categoria": r.categoria,
                    "canal": getattr(r, col_canal, ""),
                    "qtd": float(r.quant_venda), "hl": float(r.volume_hectolitro),
                    "rs": float(r.valor_liquido_item), "situacao": r.situacao_pedido}
                   for r in itens.itertuples(index=False)]

    marcas = []
    if len(itens):
        g = itens.groupby("marca", as_index=False).agg(hl=("volume_hectolitro", "sum"),
                                                       rs=("valor_liquido_item", "sum"))
        marcas = [{"marca": r.marca, "hl": float(r.hl), "rs": float(r.rs)}
                  for r in g.sort_values("rs", ascending=False).itertuples(index=False)]

    canais = []
    if len(itens):
        col = "tipo_canal_origem" if "tipo_canal_origem" in itens.columns else "canal_origem"
        g = itens.groupby(col, as_index=False).agg(rs=("valor_liquido_item", "sum"),
                                                   pedidos=("numero_pedido", "nunique"))
        canais = [{"canal": getattr(r, col), "rs": float(r.rs), "pedidos": int(r.pedidos)}
                  for r in g.sort_values("rs", ascending=False).itertuples(index=False)]

    # pedidos em risco (da próxima entrega; sem válidos, usa a menor data entre vendas)
    v = _vendas(vendas)
    data_risco = prox or (min(v["data_entrega"].dropna()) if len(v) else None)
    r = v[(v["data_entrega"] == data_risco) & v["situacao_pedido"].str.upper().isin(RISCO)]
    risco = []
    if len(r):
        g = r.groupby(["situacao_pedido", "cod_setor", "cod_cliente", "nome_fantasia", "numero_pedido"],
                      as_index=False)["valor_liquido_item"].sum()
        risco = [{"tipo": x.situacao_pedido.upper(), "setor": int(x.cod_setor), "cod_cliente": int(x.cod_cliente),
                  "cliente": x.nome_fantasia, "pedido": int(x.numero_pedido), "rs": float(x.valor_liquido_item)}
                 for x in g.sort_values("valor_liquido_item", ascending=False).itertuples(index=False)]

    # itens em falta da próxima entrega (não entram na venda do dia)
    nomes = {x["setor"]: x["nome"] for x in vendedores}
    f = v[(v["data_entrega"] == prox) & _eh_falta(v) & ~v["situacao_pedido"].str.upper().isin(FORA)] \
        if prox else v.iloc[0:0]
    faltas = [{"setor": int(x.cod_setor), "vendedor": nomes.get(int(x.cod_setor), "Outros"),
               "cod_cliente": int(x.cod_cliente), "cliente": x.nome_fantasia, "pedido": int(x.numero_pedido),
               "cod_produto": int(x.cod_produto), "produto": x.desc_produto, "qtd": float(x.quant_venda),
               "hl": float(x.volume_hectolitro), "rs": float(x.valor_liquido_item)}
              for x in f.sort_values("valor_liquido_item", ascending=False).itertuples(index=False)]
    resumo_dia = _resumo_dia(itens)
    resumo_dia["faltas_rs"] = float(sum(x["rs"] for x in faltas))
    resumo_dia["faltas_itens"] = len(faltas)

    return {
        "atualizado_em": atualizado_em.strftime("%d/%m/%Y %H:%M"),
        "proxima_entrega": prox.isoformat() if prox else None,
        "ritmo": ritmo(ref, dias),
        "dias_restantes": restantes,
        "dias_mes": len(dias),
        "kpis": _kpis_grupo(metas, itens_meta, restantes, grupo=True),
        "dia": resumo_dia,
        "mesas": mesas,
        "vendedores": vendedores,
        "clientes": clientes,
        "itens": lista_itens,
        "marcas": marcas,
        "canais": canais,
        "risco": risco,
        "faltas": faltas,
        "sku": distribuicao(itens_meta, liberados),
        "estoque": lista_estoque,
        "tarefas": _tarefas_da_equipe(tarefas, vendas, produtos, atualizado_em, vendedores),
        "avisos": avisos,
    }


def _tarefas_da_equipe(tarefas, vendas, produtos, atualizado_em, vendedores) -> dict | None:
    """Tarefas avaliadas do dia, só dos setores deste painel (recortes por usuário levam só as suas)."""
    if tarefas is None:
        return None
    setores = {v["setor"] for v in vendedores}
    return tarefas_do_dia(tarefas[tarefas["setor"].isin(setores)], vendas)
