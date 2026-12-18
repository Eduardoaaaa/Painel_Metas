"""Leitura das bases locais (vendas, produtos, metas, equipe, calendário)."""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

import pandas as pd

KPIS = ("CERVEJA", "NAB", "MKP", "FORCE")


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


def ler_fatores(caminho: str | Path) -> dict[int, float]:
    """01.20.11.csv (Código, Descrição, Fator Hecto, Peso): HL de uma caixa de cada produto."""
    f = pd.read_csv(caminho, sep=";", encoding=_codificacao(caminho), decimal=",", thousands=".")
    f.columns = [normalizar(c) for c in f.columns]
    f = f.assign(codigo=pd.to_numeric(f["codigo"], errors="coerce"),
                 fator_hecto=pd.to_numeric(f["fator_hecto"], errors="coerce")).dropna(subset=["codigo", "fator_hecto"])
    return dict(zip(f["codigo"].astype(int), f["fator_hecto"].astype(float)))


def completar_volume(vendas: pd.DataFrame, fatores: dict[int, float]) -> tuple[pd.DataFrame, int]:
    """O CORA manda volume 0 nos itens AGUARDANDO_ALOCACAO (pedido que não sai no dia seguinte, como a venda de
    sexta para segunda). Calcula quantidade x fator hecto; na venda avulsa, só a fração da caixa.
    Devolve também quantos itens continuam sem volume por falta de fator."""
    if "situacao_atend_item" not in vendas.columns:
        return vendas, 0
    sem = (vendas["volume_hectolitro"] == 0) & (vendas["situacao_atend_item"].str.upper() == "AGUARDANDO_ALOCACAO")
    hl = vendas["quant_venda"] * vendas["cod_produto"].map(fatores)
    if "fator_conversao_pedido" in vendas.columns:
        k = pd.to_numeric(vendas["fator_conversao_pedido"], errors="coerce")
        hl = hl * (k / k.groupby(vendas["cod_produto"]).transform("max")).fillna(1.0)
    return (vendas.assign(volume_hectolitro=vendas["volume_hectolitro"].where(~sem, hl.fillna(0.0))),
            int((sem & hl.isna()).sum()))


def ler_produtos(caminho: str | Path) -> pd.DataFrame:
    p = pd.read_excel(caminho)
    p.columns = [normalizar(c) for c in p.columns]
    p = p.dropna(subset=["cod"])
    p["cod"] = p["cod"].astype(int)
    for c in ["nom_prod", "nome_marca", "tipo_prod"]:
        p[c] = p[c].astype("string").str.strip()
    # coluna "HE ?" (opcional): produto conta no Volume HE quando marcado com HE/SIM/X
    col_he = next((c for c in p.columns if c == "he" or c.startswith("he_")), None)
    marca = p[col_he].fillna("").astype(str).str.strip().str.upper() if col_he else pd.Series("", index=p.index)
    p["he"] = marca.isin({"HE", "SIM", "S", "X", "1"})
    return p[["cod", "nom_prod", "nome_marca", "tipo_prod", "he"]].drop_duplicates("cod")


def _num(x) -> float:
    v = pd.to_numeric(x, errors="coerce")
    return 0.0 if pd.isna(v) else float(v)


def _txt(x) -> str:
    return "" if pd.isna(x) else str(x).strip()


def _kpi_lateral(titulo: str) -> str | None:
    t = titulo.upper()
    if "NAB ZERO" in t:
        return "NAB_ZERO"
    if "PEPSI" in t:
        return "PEPSI_P2"
    if "DEVOLU" in t:
        return "DEVOLUCAO"
    if "CONTAS" in t and "RECEBER" in t:
        return "CONTAS_RECEBER"
    if "COBERTURA" in t:
        return "COBERTURA_MATCH"
    if "HE" in re.findall(r"[A-Z]+", t):
        return "HE"
    return None


def ler_metas(caminho: str | Path) -> pd.DataFrame:
    """Blocos verticais (KPI na coluna 'KPI': CERVEJA, NAB, MKP, FORCE) e blocos laterais
    (NAB ZERO P2 e PEPSI P2, identificados pelo título acima da coluna META)."""
    bruto = pd.read_excel(caminho, header=None)
    linhas = []
    for i in range(len(bruto)):
        linha = bruto.iloc[i]
        col_kpi = next((j for j, x in enumerate(linha) if _txt(x).upper() == "KPI"), None)
        if col_kpi is None:
            continue
        nomes = [normalizar(x) if pd.notna(x) else "" for x in linha]

        def primeiro(nome, depois=-1):
            return next((j for j in range(depois + 1, len(nomes)) if nomes[j] == nome), None)

        principal = {k: primeiro(k) for k in ("cod", "nome", "mesa", "nivel_rn", "gerente", "meta", "real")}

        # linhas de dados deste cabeçalho
        dados = []
        for k in range(i + 1, len(bruto)):
            dado = bruto.iloc[k]
            if _txt(dado.iloc[col_kpi]).upper() == "KPI":
                break
            dados.append(dado)

        kpi = None
        for dado in dados:
            if _txt(dado.iloc[col_kpi]):
                kpi = _txt(dado.iloc[col_kpi]).upper()
            cod = pd.to_numeric(dado.iloc[principal["cod"]], errors="coerce")
            if pd.isna(cod):
                if kpi:
                    break
                continue
            if kpi not in KPIS:
                continue
            linhas.append({
                "kpi": kpi, "cod": int(cod), "nome": _txt(dado.iloc[principal["nome"]]),
                "mesa": _txt(dado.iloc[principal["mesa"]]).upper(),
                "nivel": _txt(dado.iloc[principal["nivel_rn"]]) if principal["nivel_rn"] is not None else "",
                "gerente": _txt(dado.iloc[principal["gerente"]]).title(),
                "meta": _num(dado.iloc[principal["meta"]]),
                "real": _num(dado.iloc[principal["real"]]) if principal["real"] is not None else 0.0,
            })

        # blocos laterais: cada META depois da principal, com título na linha de cima
        for j in [j for j, n in enumerate(nomes) if n == "meta" and j != principal["meta"]]:
            kpi_lat = _kpi_lateral(_txt(bruto.iat[i - 1, j])) if i > 0 else None
            if not kpi_lat:
                continue
            c_cod = max((c for c in range(j) if nomes[c] == "cod"), default=None)
            c_nome, c_mesa, c_real = primeiro("nome", c_cod), primeiro("mesa", c_cod), primeiro("real", j)
            c_premio = _col_premio(nomes, j)
            for dado in dados:
                cod = pd.to_numeric(dado.iloc[c_cod], errors="coerce")
                if pd.isna(cod):
                    break
                linhas.append({"kpi": kpi_lat, "cod": int(cod), "nome": _txt(dado.iloc[c_nome]),
                               "mesa": _txt(dado.iloc[c_mesa]).upper(), "nivel": "", "gerente": "",
                               "meta": _num(dado.iloc[j]), "real": _num(dado.iloc[c_real]),
                               "premio": _num(dado.iloc[c_premio]) if c_premio is not None else None})

    m = pd.DataFrame(linhas, columns=["kpi", "cod", "nome", "mesa", "nivel", "gerente", "meta", "real", "premio"])
    # completa gerente/mesa/nome dos blocos laterais pelo primeiro bloco do vendedor
    base = m[m["gerente"] != ""].drop_duplicates("cod").set_index("cod")
    for col in ("gerente", "nivel", "mesa", "nome"):
        falta = (m[col] == "") & m["cod"].isin(base.index)
        m.loc[falta, col] = m.loc[falta, "cod"].map(base[col])
    return m


def _col_premio(nomes: list[str], j: int) -> int | None:
    """Coluna 'GANHOU?' do bloco que começa na coluna META j (antes do próximo META)."""
    for c in range(j + 1, len(nomes)):
        if nomes[c] == "meta":
            return None
        if nomes[c] == "ganhou":
            return c
    return None


# metas em % cujo total da mesa vem da linha do gerente (GV)
KPIS_GV = ("DEVOLUCAO", "CONTAS_RECEBER", "COBERTURA_MATCH")


def ler_metas_gv(caminho: str | Path) -> pd.DataFrame:
    """Metas dos gerentes (GV) de Devolução e Contas a receber: bloco com título
    'DEVOLUÇÃO'/'CONTAS A RECEBER' e cabeçalho COD/NOME/MESA/META/REAL sem a coluna KPI."""
    bruto = pd.read_excel(caminho, header=None)
    linhas = []
    for i in range(len(bruto) - 1):
        cab = bruto.iloc[i + 1]
        if any(_txt(x).upper() == "KPI" for x in cab):
            continue  # bloco dos vendedores (lido em ler_metas)
        nomes = [normalizar(x) if pd.notna(x) else "" for x in cab]
        for j in range(bruto.shape[1]):
            kpi = _kpi_lateral(_txt(bruto.iat[i, j]))
            if kpi not in KPIS_GV or nomes[j] != "meta":
                continue
            c_cod = max((c for c in range(j) if nomes[c] == "cod"), default=None)
            if c_cod is None:
                continue
            c_nome = next((c for c in range(c_cod, j) if nomes[c] == "nome"), None)
            c_mesa = next((c for c in range(c_cod, j) if nomes[c] == "mesa"), None)
            c_real = next((c for c in range(j + 1, len(nomes)) if nomes[c] == "real"), None)
            c_premio = _col_premio(nomes, j)
            for k in range(i + 2, len(bruto)):
                dado = bruto.iloc[k]
                if pd.isna(pd.to_numeric(dado.iloc[c_cod], errors="coerce")):
                    break
                linhas.append({"kpi": kpi, "mesa": _txt(dado.iloc[c_mesa]).upper(),
                               "gerente": _txt(dado.iloc[c_nome]).title(),
                               "meta": _num(dado.iloc[j]), "real": _num(dado.iloc[c_real]),
                               "premio": _num(dado.iloc[c_premio]) if c_premio is not None else None})
    return pd.DataFrame(linhas, columns=["kpi", "mesa", "gerente", "meta", "real", "premio"])


def ler_estoque(caminho: str | Path) -> pd.DataFrame:
    """Produtos liberados para venda no dia (estoque_dia.csv do CORA): cod, nome, saldo disponível."""
    e = pd.read_csv(caminho, sep=";", encoding=_codificacao(caminho), dtype=str, keep_default_na=False)
    e.columns = [normalizar(c) for c in e.columns]
    col_cod = next(c for c in e.columns if c in ("codigoproduto", "codigo_produto", "cod_produto", "cod"))
    col_nome = next((c for c in e.columns if c.startswith("descricao") or c.startswith("desc")), None)
    col_saldo = next((c for c in e.columns if c.startswith("saldo")), None)

    def num(s):
        return pd.to_numeric(s.str.strip().str.replace(".", "", regex=False).str.replace(",", ".", regex=False),
                             errors="coerce")

    out = pd.DataFrame({"cod": pd.to_numeric(e[col_cod].str.strip(), errors="coerce"),
                        "nome": e[col_nome].str.strip() if col_nome else "",
                        "saldo": num(e[col_saldo]).fillna(0.0) if col_saldo else 0.0})
    out = out.dropna(subset=["cod"])
    out["cod"] = out["cod"].astype(int)
    return out.drop_duplicates("cod").reset_index(drop=True)


def _data_excel(serie: pd.Series) -> pd.Series:
    """Data vinda do Excel: datetime de verdade, texto ISO (2026-12-08) ou brasileiro (08/12/2026)."""
    if pd.api.types.is_datetime64_any_dtype(serie):
        return serie.dt.date
    txt = serie.astype("string").str.strip()
    iso = txt.str.match(r"^\d{4}-\d{2}-\d{2}").fillna(False)
    out = pd.to_datetime(txt.where(~iso), dayfirst=True, errors="coerce")
    out = out.fillna(pd.to_datetime(txt.where(iso).str[:10], format="%Y-%m-%d", errors="coerce"))
    return out.dt.date


def texto_orig(t: pd.DataFrame) -> pd.Series:
    if "texto_da_tarefa" not in t.columns:
        return pd.Series("", index=t.index)
    return t["texto_da_tarefa"].astype("string").fillna("").str.strip().astype(str)


def ler_historico(caminho: str | Path) -> pd.DataFrame:
    """historico_compras.xlsx (notas de venda): cliente, data e código do produto.
    A planilha é grande; a leitura fica guardada em .historico_cache.pkl até o arquivo mudar."""
    caminho = Path(caminho)
    cache = caminho.with_name(".historico_cache.pkl")
    marca = f"{caminho.stat().st_mtime_ns}-{caminho.stat().st_size}"
    if cache.exists():
        try:
            c = pd.read_pickle(cache)
            if c.attrs.get("marca") == marca:
                return c
        except Exception:
            pass
    import openpyxl
    wb = openpyxl.load_workbook(caminho, read_only=True)
    ws = wb.worksheets[0]
    linhas = ws.iter_rows(values_only=True)
    cab = [normalizar(c) for c in next(linhas)]
    i_tipo, i_data, i_st = cab.index("tipo_movto"), cab.index("dt_operacao"), cab.index("status")
    i_cli, i_prod = cab.index("cliente"), cab.index("produto")
    reg = [(r[i_cli], r[i_data], r[i_prod]) for r in linhas
           if r[i_tipo] == 51 and str(r[i_st]).strip() == "A" and r[i_cli] is not None]
    wb.close()
    h = pd.DataFrame(reg, columns=["cliente", "data", "cod"])
    h["data"] = pd.to_datetime(h["data"], errors="coerce").dt.date
    h = h.dropna().drop_duplicates()
    h["cliente"] = h["cliente"].astype(int)
    h["cod"] = h["cod"].astype(int)
    h = h.reset_index(drop=True)
    h.attrs["marca"] = marca
    h.to_pickle(cache)
    return h


def ler_notas_mes(caminho: str | Path) -> pd.DataFrame:
    """compras_mes.xlsx (notas do mês, mesmo layout do histórico): cliente, cod, produto, data do pedido, emissao,
    pedido, rs (Total) e bonif (nota tipo 52). Vendas (51) e bonificações (52) sem motivo de cancelamento.
    data = Data Captura Pedido (ou Dt. Operacao quando a captura vem zerada)."""
    m = pd.read_excel(caminho)
    m.columns = [normalizar(str(c).strip()) for c in m.columns]
    m = m.loc[:, ~pd.Index(m.columns).duplicated()]
    falta = {"tipo_movto", "cliente", "produto"} - set(m.columns)
    if falta:
        raise ValueError(f"{Path(caminho).name} sem a(s) coluna(s): {', '.join(sorted(falta))}")
    m = m[pd.to_numeric(m["tipo_movto"], errors="coerce").isin([51, 52])]
    if "mot_cancelamento" in m.columns:
        m = m[m["mot_cancelamento"].astype(str).str.strip().isin(["", "nan", "None"])]
    dt = lambda c: pd.to_datetime(m[c], errors="coerce") if c in m.columns else pd.Series(pd.NaT, index=m.index)
    desc = next((c for c in m.columns if c.startswith("descri")), None)
    out = pd.DataFrame({"cliente": pd.to_numeric(m["cliente"], errors="coerce"),
                        "cod": pd.to_numeric(m["produto"], errors="coerce"),
                        "produto": m[desc].astype(str).str.strip() if desc else "",
                        "data": dt("data_captura_pedido").fillna(dt("dt_operacao")).dt.date,
                        "emissao": dt("emissao").dt.date,
                        "pedido": m["nr_pedido"].astype(str).str.strip() if "nr_pedido" in m.columns else "",
                        "rs": pd.to_numeric(m["total"], errors="coerce").fillna(0.0) if "total" in m.columns else 0.0,
                        "bonif": pd.to_numeric(m["tipo_movto"], errors="coerce") == 52})
    return out.dropna(subset=["cliente", "cod"]).astype({"cliente": int, "cod": int}).reset_index(drop=True)


def ler_compras_mes(caminho: str | Path, notas: pd.DataFrame | None = None) -> pd.DataFrame:
    """Produtos comprados no mês por cliente e data do pedido (cliente, cod, produto, data). Bonificação não é compra."""
    n = ler_notas_mes(caminho) if notas is None else notas
    return n.loc[~n["bonif"], ["cliente", "cod", "produto", "data"]].dropna(subset=["data"]) \
        .drop_duplicates(["cliente", "cod", "data"]).reset_index(drop=True)


CAT_TAREFA = {"BEER": "Cerveja", "NAB": "NAB", "MKTPLACE": "MKP", "MATCH": "Match"}


def ler_tarefas(caminho: str | Path) -> pd.DataFrame:
    """Exportação de tarefas (tarefas.xlsx): uma linha por tarefa de PDV.
    Devolve visita (date), pdv, setor, categoria (Cerveja, NAB, MKP, Match ou Outras), completa (bool),
    texto, qsol, qcomp, pontos (Pontuação), validada (bool), tipo_tarefa (mensal/diária) e id_task."""
    t = pd.read_excel(caminho)
    t.columns = [normalizar(c) for c in t.columns]
    falta = {"data_visita", "pdv", "setor"} - set(t.columns)
    if falta:
        raise ValueError(f"{Path(caminho).name} sem a(s) coluna(s): {', '.join(sorted(falta))}")
    t = t.dropna(subset=["data_visita", "pdv", "setor"]).copy()
    cat = t["categoria"].astype("string").str.strip().str.upper().map(CAT_TAREFA) if "categoria" in t.columns \
        else pd.Series(pd.NA, index=t.index, dtype="string")
    texto = t["texto_da_tarefa"].astype("string").str.upper().fillna("") if "texto_da_tarefa" in t.columns \
        else pd.Series("", index=t.index)
    # sem categoria: as de cerveja (SKUs distintos de cerveja, missão Corona) contam como Cerveja
    cerveja = texto.str.contains("CERVEJA|CORONA", regex=True)
    cat = cat.where(cat.notna(), cerveja.map({True: "Cerveja", False: "Outras"}))
    completa = pd.to_numeric(t["completa"], errors="coerce").fillna(0) >= 1 if "completa" in t.columns \
        else pd.Series(False, index=t.index)
    num = lambda c: pd.to_numeric(t[c], errors="coerce") if c in t.columns else pd.Series(float("nan"), index=t.index)
    out = pd.DataFrame({"visita": _data_excel(t["data_visita"]),
                        "pdv": pd.to_numeric(t["pdv"], errors="coerce"),
                        "setor": pd.to_numeric(t["setor"], errors="coerce"),
                        "categoria": cat.astype(str), "completa": completa.astype(bool),
                        "texto": texto_orig(t), "qsol": num("qtd_solicitada"), "qcomp": num("qtd_ja_comprada"),
                        "pontos": num("pontuacao").fillna(0),
                        "validada": num("validada").fillna(0) >= 1,
                        "tipo_tarefa": t["mensal_diaria"].astype("string").fillna("") if "mensal_diaria" in t.columns else "",
                        "id_task": t["id_task_pool"].astype("string").fillna("") if "id_task_pool" in t.columns else ""})
    out = out.dropna(subset=["visita", "pdv", "setor"])
    out["pdv"] = out["pdv"].astype(int)
    out["setor"] = out["setor"].astype(int)
    return out.reset_index(drop=True)


def ler_p2(caminho: str | Path) -> pd.DataFrame:
    """Produtos de NAB Zero P2 e Pepsi P2 (coluna 'Embal 13' do volume_P2.xlsx)."""
    p = pd.read_excel(caminho)
    p.columns = [normalizar(c) for c in p.columns]
    col = next(c for c in p.columns if c.startswith("embal"))
    grupos = {"NAB ZERO": "NAB_ZERO", "PEPSI P2": "PEPSI_P2"}
    p["grupo"] = p[col].astype(str).str.strip().str.upper().map(grupos)
    p = p.dropna(subset=["cod", "grupo"])
    p["cod"] = pd.to_numeric(p["cod"], errors="coerce")
    p = p.dropna(subset=["cod"])
    p["cod"] = p["cod"].astype(int)
    return p[["cod", "grupo"]].drop_duplicates("cod").reset_index(drop=True)


def ler_equipe(caminho: str | Path) -> pd.DataFrame:
    e = pd.read_excel(caminho)
    e.columns = [normalizar(c) for c in e.columns]
    e = e.dropna(subset=["setor"])
    e["setor"] = e["setor"].astype(int)
    e["mesa"] = e["mesa"].astype(str).str.strip().str.upper()
    return e[["setor", "dono", "gerente", "mesa"]]


PERFIS = ("diretoria", "gerente", "vendedor", "mkp", "tv")


def ler_usuarios(caminho: str | Path) -> pd.DataFrame:
    """usuarios.xlsx: Login | Senha | Perfil (diretoria, gerente, vendedor, mkp, tv) | Acesso | Nome.
    Acesso: gerente -> mesa (MESA A / A); vendedor -> código do setor; demais em branco."""
    u = pd.read_excel(caminho, dtype=str)
    u.columns = [normalizar(c) for c in u.columns]
    falta = {"login", "senha", "perfil"} - set(u.columns)
    if falta:
        raise ValueError(f"usuarios.xlsx sem a(s) coluna(s): {', '.join(sorted(falta))}")
    for c in ("acesso", "nome"):
        if c not in u.columns:
            u[c] = ""
    u = u.fillna("")
    u = u[u["login"].str.strip() != ""].copy()
    u["login"] = u["login"].str.strip().str.lower()
    u["senha"] = u["senha"].str.strip()
    u["perfil"] = u["perfil"].map(lambda x: normalizar(x).replace("_", ""))
    u["nome"] = u["nome"].str.strip()
    erros = []
    for r in u.itertuples(index=False):
        if r.perfil not in PERFIS:
            erros.append(f"{r.login}: perfil '{r.perfil}' inválido (use {', '.join(PERFIS)})")
        if not r.senha:
            erros.append(f"{r.login}: senha em branco")
    dup = sorted(set(u.loc[u["login"].duplicated(), "login"]))
    if dup:
        erros.append("login repetido: " + ", ".join(dup))

    def acesso(r):
        a = str(r.acesso).strip().upper()
        if r.perfil == "gerente":
            a = a if a.startswith("MESA") else f"MESA {a}"
            if a in ("MESA ", "MESA"):
                erros.append(f"{r.login}: gerente sem a mesa na coluna Acesso")
            return a
        if r.perfil == "vendedor":
            n = pd.to_numeric(a.replace(".0", ""), errors="coerce")
            if pd.isna(n):
                erros.append(f"{r.login}: vendedor sem o código do setor na coluna Acesso")
                return ""
            return str(int(n))
        return ""
    u["acesso"] = [acesso(r) for r in u.itertuples(index=False)]
    if erros:
        raise ValueError("Erros na usuarios.xlsx:\n- " + "\n- ".join(erros))
    return u[["login", "senha", "perfil", "acesso", "nome"]].reset_index(drop=True)


def ler_calendario(caminho: str | Path) -> list[date]:
    c = pd.read_excel(caminho)
    c.columns = [normalizar(x) for x in c.columns]
    datas = pd.to_datetime(c["data"], dayfirst=True, errors="coerce").dropna().dt.date
    return sorted(set(datas))


def escrever_calendario(caminho: str | Path, dias: list[date]) -> None:
    pd.DataFrame({"Data": pd.to_datetime(dias)}).to_excel(caminho, index=False)
