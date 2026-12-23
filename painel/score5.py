"""Acompanhamento Score 5: tarefa de faturamento de cerveja e portfólio ideal por cliente.

SCORE5.xlsx            base fechada: CHAVE PDV | RN | BASE | NOME PDV | META TASK (R$ de cerveja no mês)
PlanificPortfolio.xlsx exportação do Planificador Portfolio (Sales Lab): meta dos dois itens e os SKUs já comprados

Realizado = já faturado + pedidos lançados que ainda vão ser entregues, como no resto do painel.
Faturado: mesma regra do Planificador Score 5 da companhia (conferida em 72 de 72 clientes em 16/12/2026):
notas de venda (51) e de bonificação (52) de cerveja do mês, sem Beats (compras_mes.xlsx). SKUs já comprados: colunas do Planificador;
um SKU de nota do mês (compras_mes.xlsx) conta como comprado mesmo se o Planificador foi exportado antes;
um pedido só soma SKU quando a coluna do produto ainda está zerada. Corona 600 fica fora (só entra digitada).
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pandas as pd

from painel.dados import normalizar

ITENS = {"CORE": (("Inteira", "inteira"), ("RGB", "rgb")),
         "HIGH END": (("600 ml HE", "600"), ("Long Neck HE", "ln"), ("Long Neck Zero", "ln_zero"))}
# Corona 600 só entra digitada no sistema e não conta para o cliente: fica fora do portfólio
FORA_DO_PORTFOLIO = {"COR 600"}
MARCAS = {"SPT": "Spaten", "STL": "Stella", "STL PG": "Stella Pure Gold", "BUD": "Budweiser", "COR": "Corona",
          "ORI": "Original", "MIC": "Michelob", "AP": "Antarctica", "BC": "Brahma Chopp", "SK": "Skol", "OUTROS": "Outros"}


def ler_score5(caminho: str | Path) -> pd.DataFrame:
    """Base fechada: pdv, rn, base (CORE ou HIGH END), nome e meta (R$ de cerveja)."""
    s = pd.read_excel(caminho)
    s.columns = [normalizar(c) for c in s.columns]
    falta = {"chave_pdv", "rn", "base", "meta_task"} - set(s.columns)
    if falta:
        raise ValueError(f"{Path(caminho).name} sem a(s) coluna(s): {', '.join(sorted(falta))}")
    out = pd.DataFrame({"pdv": pd.to_numeric(s["chave_pdv"].astype(str).str.split("_").str[-1], errors="coerce"),
                        "rn": pd.to_numeric(s["rn"], errors="coerce"),
                        "base": s["base"].astype(str).str.strip().str.upper(),
                        "nome": s["nome_pdv"].astype(str).str.strip() if "nome_pdv" in s.columns else "",
                        "meta": pd.to_numeric(s["meta_task"], errors="coerce").fillna(0.0)})
    out = out.dropna(subset=["pdv", "rn"]).drop_duplicates("pdv")
    return out.astype({"pdv": int, "rn": int}).reset_index(drop=True)


def ler_portfolio(caminho: str | Path) -> dict[int, dict]:
    """pdv -> {"metas": {"inteira": 6, ...}, "skus": {"SK 600": 1, ...}} do Planificador Portfolio.
    As colunas de 600 ml aparecem duas vezes no arquivo (High End e Core); vale a que está preenchida."""
    p = pd.read_excel(caminho)
    nomes = [re.sub(r"\s+", " ", re.sub(r"\.\d+$", "", str(c))).strip().upper() for c in p.columns]
    if "CHAVE PDV" not in nomes or "RGB" not in nomes:
        raise ValueError(f"{Path(caminho).name} não parece a exportação do Planificador Portfolio")
    i_pdv, i_rgb = nomes.index("CHAVE PDV"), nomes.index("RGB")
    col_meta = {"600": "600", "LN": "ln", "LN ZERO": "ln_zero", "LITRINHO": "litrinho", "INTEIRA": "inteira",
                "LITRO": "litro", "RGB": "rgb"}
    out = {}
    for r in p.itertuples(index=False):
        if not re.search(r"\d+$", str(r[i_pdv])):
            continue
        metas, skus = {}, {}
        for i, (n, v) in enumerate(zip(nomes, r)):
            v = pd.to_numeric(v, errors="coerce")
            if pd.isna(v):
                continue
            if i <= i_rgb and n in col_meta:
                metas[col_meta[n]] = int(v)
            elif i > i_rgb and re.search(r" (600|LN|LN ZERO|300|1000)$", n):
                skus[n] = max(skus.get(n, 0), int(v))
        out[int(str(r[i_pdv]).split("_")[-1])] = {"metas": metas, "skus": skus}
    return out


def coluna_do_produto(nome: str, base: str) -> str | None:
    """Coluna do Planificador em que o produto conta ('SKOL 600ML' -> 'SK 600') ou None se não é do portfólio."""
    n = " ".join(str(nome).upper().split())
    if "BEATS" in n or re.search(r"\b(LT|LATA|PET|BARRIL|KEG)\b", n):
        return None
    if re.search(r"\b600 ?ML?\b", n):
        tam = "600"
    elif base == "CORE" and re.search(r"\b300 ?ML?\b", n):
        tam = "300"
    elif base == "CORE" and re.search(r"\bGFA\b", n) and re.search(r"\b(1 ?L|990 ?ML?)\b", n):
        tam = "1000"
    elif base == "HIGH END" and (re.search(r"\b(LONG NECK|LN)\b", n) or n.startswith("CORONITA")):
        tam = "LN ZERO" if re.search(r"\b(ZERO|CERO)\b", n) else "LN"
    else:
        return None
    marca = "OUTROS"
    for rx, m in ((r"^STELLA.*PURE GOLD", "STL PG"), (r"^STELLA", "STL"), (r"^SPATEN", "SPT"), (r"^BUDWEISER", "BUD"),
                  (r"^CORON", "COR"), (r"^ORIGINAL", "ORI"), (r"^MICHELOB", "MIC"), (r"^ANTARCTICA PILSEN", "AP"),
                  (r"^BRAHMA CHOPP", "BC"), (r"^SKOL(?! PURO)", "SK")):
        if re.search(rx, n):
            marca = m
            break
    validas = {"CORE": {"600": "AP BC BUD ORI SK SPT STL STL_PG", "300": "AP BC BUD ORI SK", "1000": "AP BC BUD ORI SK"},
               "HIGH END": {"600": "SPT STL STL_PG BUD ORI", "LN": "COR STL STL_PG SPT MIC BUD",
                            "LN ZERO": "BUD COR"}}[base][tam].replace("STL_PG", "STL-PG").split()
    if marca.replace(" ", "-") not in validas:
        if base == "HIGH END":      # no High End só contam as marcas premium
            return None
        marca = "OUTROS"
    return f"{marca} {tam}"


def _nome_coluna(col: str) -> str:
    """'STL PG 600' -> 'Stella Pure Gold 600 ml' (texto que aparece no painel)."""
    for fim, txt in ((" LN ZERO", "Long Neck Zero"), (" LN", "Long Neck"), (" 1000", "1 L"), (" 600", "600 ml"), (" 300", "300 ml")):
        if col.endswith(fim):
            return f"{MARCAS.get(col[:-len(fim)], col[:-len(fim)].title())} {txt}"
    return col


def _colunas_do_item(item: str, base: str, skus: dict) -> list[str]:
    tams = {"inteira": ("600",), "600": ("600",), "litrinho": ("300",), "litro": ("1000",), "rgb": ("600", "300", "1000"),
            "ln": ("LN",), "ln_zero": ("LN ZERO",)}[item]
    so_core = {"AP", "BC", "SK"}
    return [c for c in skus if any(re.fullmatch(rf"(.+) {t}", c) and not (t == "LN" and c.endswith("ZERO")) for t in tams)
            and not (base == "HIGH END" and c.rsplit(" ", 1)[0] in so_core)
            and not (base == "CORE" and c.startswith("COR "))
            and c not in FORA_DO_PORTFOLIO]


def dias_sem_nota(ate: date | None, prox: date | None, dias: list[date]) -> list[date]:
    """Dias úteis do calendário entre a última nota do arquivo do mês e a próxima entrega (faturamento que falta)."""
    if prox is None:
        return []
    return [d for d in dias if d < prox and d.month == prox.month and (ate is None or d > ate)]


def montar(base: pd.DataFrame, portfolio: dict[int, dict], notas: pd.DataFrame | None, pedidos: pd.DataFrame,
           produtos: pd.DataFrame, prox: date | None, dias: list[date], estoque: pd.DataFrame | None = None) -> dict:
    """estoque: com ele, a lista do que falta só sugere SKU com saldo. notas: painel.dados.ler_notas_mes. pedidos: vendas válidas da base (painel.calculo._validas)."""
    cerveja = set(produtos.loc[produtos["tipo_prod"].fillna("").str.strip().str.lower().str.startswith("cerveja")
                               & ~produtos["nom_prod"].fillna("").str.upper().str.contains("BEATS"), "cod"])
    pdvs = set(base["pdv"])
    com_saldo = set(estoque.loc[estoque["saldo"] > 0, "cod"]) if estoque is not None else set(produtos["cod"])
    nome_est = dict(zip(estoque["cod"], estoque["nome"])) if estoque is not None else {}
    vendaveis = {b: {coluna_do_produto(nome_est.get(c, n), b) for c, n in zip(produtos["cod"], produtos["nom_prod"])
                     if c in cerveja and c in com_saldo} for b in ITENS}
    ref = prox or date.today()
    no_mes = lambda s: s.map(lambda d: pd.notna(d) and (d.year, d.month) == (ref.year, ref.month)).astype(bool)
    ate, fat, ja_nota = None, {}, set()
    if notas is not None and len(notas):
        n = notas[no_mes(notas["emissao"])]
        ate = max(n["emissao"]) if len(n) else None
        ja_nota = set(notas["pedido"])
        nc = n[n["cod"].isin(cerveja) & n["cliente"].isin(pdvs)]
        fat = nc.groupby("cliente")["rs"].sum().to_dict()
        # SKUs das notas do mês: contam como comprados mesmo depois da exportação do Planificador Portfolio
        nome_prod = dict(zip(produtos["cod"], produtos["nom_prod"]))
        prod_nota = {int(c): {nome_prod.get(k, d) for k, d in zip(g["cod"], g["produto"])} for c, g in nc.groupby("cliente")}
    else:
        prod_nota = {}
    # pedidos que ainda vão ser entregues no mês e não viraram nota
    p = pedidos[pedidos["cod_cliente"].isin(pdvs) & pedidos["cod_produto"].isin(cerveja)]
    p = p[no_mes(p["data_entrega"])]
    p = p[~p["numero_pedido"].map(lambda x: str(x).strip()).isin(ja_nota).astype(bool)]
    rs_ped = p.groupby("cod_cliente")["valor_liquido_item"].sum().to_dict()
    prod_ped = {int(c): set(zip(g["cod_produto"], g["desc_produto"])) for c, g in p.groupby("cod_cliente")}

    clientes = []
    for r in base.itertuples(index=False):
        pf = portfolio.get(r.pdv, {"metas": {}, "skus": {}})
        skus = dict(pf["skus"])
        if r.base in ITENS:
            for desc in prod_nota.get(r.pdv, ()):
                col = coluna_do_produto(desc, r.base)
                if col and col in skus:
                    skus[col] = max(skus[col], 1)
        novos = {}
        for _, desc in prod_ped.get(r.pdv, ()):
            col = coluna_do_produto(desc, r.base) if r.base in ITENS else None
            if col and not skus.get(col, 0):
                novos[col] = 1
        itens = []
        rotulos = dict((k, rot) for rot, k in ITENS.get(r.base, ()))
        rotulos.update({k: v for k, v in (("litrinho", "Litrinho"), ("litro", "Litro")) if k not in rotulos})
        for k, meta in pf["metas"].items():
            cols = _colunas_do_item(k, r.base, skus)
            itens.append({"n": rotulos.get(k, k.upper()), "m": meta, "j": sum(skus[c] for c in cols),
                          "p": sum(1 for c in cols if c in novos),
                          "ok": [_nome_coluna(c) for c in cols if skus[c]], "ped": [_nome_coluna(c) for c in cols if c in novos],
                          "falta": [_nome_coluna(c) for c in cols if not skus[c] and c not in novos and not c.startswith("OUTROS")
                                    and c in vendaveis.get(r.base, ())],
                          # planificador: coluna -> 1 comprou, 2 em pedido, 0 falta com estoque, 3 falta sem estoque/não ofertável
                          "k": [[c, 1 if skus[c] else 2 if c in novos else
                                 0 if not c.startswith("OUTROS") and c in vendaveis.get(r.base, ()) else 3] for c in cols]})
        clientes.append({"c": r.pdv, "s": r.rn, "b": r.base, "n": re.sub(r"^S5\s+", "", r.nome), "m": float(r.meta),
                         "f": float(fat.get(r.pdv, 0.0)), "p": float(rs_ped.get(r.pdv, 0.0)), "i": itens})
    nomes = {k[0]: _nome_coluna(k[0]) for c in clientes for i in c["i"] for k in i["k"]}
    return {"fat_ate": ate.isoformat() if ate else None, "nomes": nomes,
            "sem_nota": [d.isoformat() for d in dias_sem_nota(ate, prox, dias)], "clientes": clientes}


def ideal(cli: dict, com_pedidos: bool = True) -> bool:
    """Portfólio ideal: atingir obrigatoriamente os dois itens definidos para o cliente."""
    return len(cli["i"]) >= 2 and all(i["j"] + (i["p"] if com_pedidos else 0) >= i["m"] for i in cli["i"])


def filtrar(score: dict | None, setores: set[int] | None) -> dict | None:
    """Só os clientes dos setores dados (None = todos)."""
    if score is None or setores is None:
        return score
    return {**score, "clientes": [c for c in score["clientes"] if c["s"] in setores]}
