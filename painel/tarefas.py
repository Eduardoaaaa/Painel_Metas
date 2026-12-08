"""Validação das tarefas dos PDVs pelo enunciado de cada uma.

Cada texto vira uma regra (tipo, alvo, meta). O alvo (produto ou grupo citado na tarefa) é ligado aos
códigos de produto pela planilha grupos_tarefas.xlsx, que o gerar.py cria e completa sozinho com uma
sugestão automática; o usuário pode corrigir os códigos lá.

Tipos:
  caixas   "cobertura/venda de N caixa(s) de X", "[VM] 1 cx de X", missões e nomes de produto soltos:
           já comprado no mês + caixas de X compradas no dia >= meta
  skus     "N SKUs distintos de X": já comprado + SKUs diferentes de X no dia >= meta
  reais    "venda de N reais de X": já comprado + R$ de X no dia >= meta
  qualquer "qualquer SKU de X" / "qualquer produto": comprou algo de X no dia
  novo_sku "cada SKU de X sem compra há N meses": comprou no dia um SKU de X que o PDV não comprou
           nos últimos N meses (historico_compras.xlsx)
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- enunciado -> regra
@dataclass
class Regra:
    tipo: str            # caixas | skus | reais | qualquer | novo_sku | sem_regra
    alvo: str = ""
    meta: float = 1.0
    dias: int = 0        # novo_sku: janela sem compra


_TAG = re.compile(r"\[[^\]]*\]")


def _alvo(s: str) -> str:
    s = re.sub(r"\bNO MES\b", "", s)
    return re.sub(r"\s+", " ", s).strip(" .:-")


def ler_enunciado(texto, qsol=None) -> Regra:
    """Entende o texto da tarefa. qsol (QTD Solicitada) prevalece sobre o número do texto."""
    bruto = norm(texto)
    t = _TAG.sub(" ", bruto).strip()
    t = re.sub(r"\s+", " ", t)
    meta_planilha = float(qsol) if qsol is not None and pd.notna(qsol) and float(qsol) > 0 else None

    def meta(n):
        return meta_planilha or float(n)

    if m := re.search(r"POR CADA SKU DE (\w+) SEM COMPRA HA (\d+) MES", t):
        return Regra("novo_sku", m.group(1), 1.0, int(m.group(2)) * 30)
    if re.search(r"COBERTURA DE QUALQUER PRODUTO", t):
        return Regra("qualquer", "QUALQUER PRODUTO")
    if m := re.search(r"QUALQUER (?:SKU|ITEM) DE (.+?)(?: \(| NA SECAO|$)", t):
        return Regra("qualquer", _alvo(m.group(1)))
    if m := re.match(r"^([A-Z ]+): .*QUALQUER SKU DA INDUSTRIA", t):
        return Regra("qualquer", _alvo(m.group(1)))
    if m := re.search(r"(\d+) SKUS DISTINTOS D[AEO]S? (.+)$", t):
        return Regra("skus", _alvo(m.group(2)), meta(m.group(1)))
    if m := re.search(r"(\d+) REAIS DE (.+)$", t):
        return Regra("reais", _alvo(m.group(2)), meta(m.group(1)))
    if m := re.search(r"(?:COBERTURA|VENDA) DE (\d+) CAIXA\(S\) DE (.+)$", t):
        return Regra("caixas", _alvo(m.group(2)), meta(m.group(1)))
    if m := re.match(r"^(\d+) CXS? (?:DE )?(.+)$", t):
        return Regra("caixas", _alvo(m.group(2)), meta(m.group(1)))
    if m := re.search(r"CONCLUIR A MISSAO DE (.+)$", t):
        return Regra("caixas", _alvo(m.group(1)), meta(1))
    # nome de produto solto ("BEATS.", "GUARANA ANTARCTICA LT 350", "RED BULL SABORES (...)")
    if t and len(t) <= 90 and not re.search(r"\b(AUXILIE|AJUDE|GANHE|COMPRAR|VENDA)\b", t):
        return Regra("caixas", _alvo(t), meta(1))
    return Regra("sem_regra")


# ---------------------------------------------------------------- alvo -> produtos (sugestão automática)
_VARIANTES = {"ZERO", "CERO", "BLACK", "TWIST", "DIET", "UVA", "PURE", "GOLD", "PURO", "MALTE", "DUPLO",
              "SUBZERO", "BEATS", "MIX", "SENSES", "FIBRAS", "SODA", "TONICA"}
_EMBALAGENS = {"LATA", "LT", "LN", "LONG", "NECK", "PET", "INTEIRA", "LITRO", "LITRINHO", "MULTPACK", "MULTIPACK",
               "CX", "OW", "GFA", "ML", "L", "SLEEK"}

# grupos conhecidos: alvo -> função(produto) -> bool
_IND = {
    "MONDELEZ": r"\b(TRIDENT|HALLS|ADAMS|BUBBALOO|LACTA|OREO|TANG|BIS)\b",
    "AGUA": r"\bAGUA\b|\bINDAIA\b|\bMINALBA\b|ACQUA PANNA",
    "DIAGEO": r"TANQUERAY|SMIRNOFF|WHITE HORSE|BUCHANANS|JOHNNIE WALKER|OLD PARR|BLACK & WHITE|YPIOCA|GORDONS|KETEL ONE|CIROC",
    "PERNOD RICARD": r"ABSOLUT|BEEFEATER|CHIVAS|BALLANTINES|PASSPORT|ORLOFF|JAMESON",
    "CROQUES": r"CROQUES",
    "CIA MULLER BEBIDAS": r"\b51\b|PIRASSUNUNGA",
}


@dataclass
class Prod:
    cod: int
    nome: str          # normalizado
    categoria: str | None
    he: bool
    red_bull: bool


def _volume(nome: str) -> int | None:
    if m := re.search(r"(\d+(?:[.,]\d+)?)\s*ML\b", nome):
        return int(float(m.group(1).replace(",", ".")))
    if m := re.search(r"(\d+(?:[.,]\d+)?)\s*(?:L|LT|LITROS?)\b", nome):
        v = float(m.group(1).replace(",", "."))
        return int(v * 1000) if v < 20 else int(v)
    if m := re.search(r"PET (\d)[.,](\d)\b", nome):          # "Pet 1,5 Shrink"
        return int(float(f"{m.group(1)}.{m.group(2)}") * 1000)
    return None


def _embalagem(nome: str) -> str | None:
    if re.search(r"LONG NECK|\bLN\b", nome):
        return "LN"
    if re.search(r"\bLATA\b|\bLT\b", nome):
        return "LATA"
    if re.search(r"\bPET\b", nome):
        return "PET"
    if re.search(r"ONE WAY|\bOW\b", nome):
        return "OW"
    if re.search(r"\bGFA\b|\bGARRAFA\b|\bVD\b|600 ?ML|\bINTEIRA\b|\bLITRO\b|\bLITRINHO\b", nome):
        return "VIDRO"
    return None


def _multipack(nome: str) -> bool:
    return bool(re.search(r"MULTI?PACK|MULTPACK", nome))


def _palavras(nome: str) -> set[str]:
    return set(re.findall(r"[A-Z][A-Z0-9]*", nome))     # H2OH fica inteiro


def _primeira(nome: str) -> str:
    m = re.search(r"[A-Z][A-Z0-9]*", nome)
    return m.group(0) if m else ""


def _produto_bate(alvo: str, p: Prod) -> bool:
    """Alvo com nome de produto (ex.: SKOL PILSEN LATA 269, PEPSI PET 1L, CORONA LONG NECK)."""
    a = re.sub(r"\bGFA ?(\d{3})\b", r"\1ML VIDRO", alvo)                     # SKOL GFA300 CX23
    a = re.sub(r"\b(CX|DZ)\d+\b|\bBARRIL\d*\b|\bL\d+\b", " ", a)
    a = a.replace("LITRINHO", "300ML VIDRO").replace("INTEIRA", "600ML VIDRO").replace("LITRO", "1L VIDRO")
    a = re.sub(r"\bPET (\d{4})\b", lambda m: f"PET {m.group(1)}ML", a)       # PET 2000 -> 2000ML
    a = re.sub(r"\b(LATA|LT|LONG NECK|LN) (\d{3})\b", r"\1 \2ML", a)        # LATA 350 -> 350ML
    a = a.replace("SKOL PILSEN", "SKOL")                                     # na base é só "Skol"
    if re.match(r"CORONA (LONG NECK|LN) 210", a):                            # é a Coronita
        a = a.replace("CORONA", "CORONITA").replace("LONG NECK", "OW")
    marca = _palavras(re.sub(r"\d+(?:[.,]\d+)?\s*(ML|L)\b|\b\d+\b", " ", a)) - _EMBALAGENS - {"VIDRO"}
    nome = p.nome.replace(" CHP ", " ")
    pal = _palavras(nome)
    # todas as palavras da marca no nome e o nome começa pela mesma marca (Original != Absolut Original)
    if not marca or not marca <= pal or _primeira(a) != _primeira(nome):
        return False
    if (pal & _VARIANTES) - marca:                     # Pepsi Black não é Pepsi; Stella Pure Gold não é Stella
        return False
    emb_a = "VIDRO" if "VIDRO" in a else _embalagem(a)
    emb_p = _embalagem(nome)
    # inteira/litrinho aceitam one way; long neck aceita one way do mesmo tamanho (Budweiser OW 330)
    if emb_a and emb_p and emb_a != emb_p and not (emb_a in ("VIDRO", "LN") and emb_p == "OW"):
        return False
    if emb_a and not emb_p:
        return False
    vol_a, vol_p = _volume(a), _volume(nome)
    if vol_a and vol_p and abs(vol_a - vol_p) > (30 if emb_a == "LN" else 5):
        return False
    if vol_a and not vol_p and not re.search(r"\d+M\b", nome):   # nome cortado sem tamanho: não arrisca
        return False
    if _multipack(a) and not _multipack(nome):
        return False
    return True


def sugerir_codigos(alvo: str, produtos: list[Prod]) -> list[int]:
    a = norm(alvo)
    base = re.sub(r"\s*\(.*\)", "", a).strip()          # sem a lista entre parênteses
    cerv = lambda p: p.categoria == "Cerveja"
    nab = lambda p: p.categoria in ("NAB", "NAB e MKP")
    mkp = lambda p: p.categoria in ("MKP", "NAB e MKP")
    vidro_ret = lambda p: bool(re.search(r"\bGFA VD\b|\bVD\b", p.nome)) or (
        bool(re.search(r"600 ?ML", p.nome)) and not re.search(r"ONE WAY|\bOW\b", p.nome))
    ln = lambda p: _embalagem(p.nome) == "LN"
    regras = {
        "QUALQUER PRODUTO": lambda p: True,
        "CERVEJA": cerv, "NAB": nab, "MARKETPLACE": mkp,
        "HE": lambda p: p.he, "HE LN": lambda p: p.he and ln(p), "LONG NECKS HE": lambda p: p.he and ln(p),
        "LONG NECK HIGH END": lambda p: p.he and ln(p), "LONG NECK PREMIUM": lambda p: p.he and ln(p),
        "RGB": lambda p: cerv(p) and vidro_ret(p), "RGB (SEM CRAFT)": lambda p: cerv(p) and vidro_ret(p),
        "RGB 300 ML": lambda p: cerv(p) and vidro_ret(p) and _volume(p.nome) == 300,
        "INTEIRA": lambda p: cerv(p) and vidro_ret(p) and _volume(p.nome) == 600,
        "INTEIRA (SEM CRAFT)": lambda p: cerv(p) and vidro_ret(p) and _volume(p.nome) == 600,
        "LITRINHO": lambda p: cerv(p) and _volume(p.nome) == 300,
        "600ML": lambda p: cerv(p) and _volume(p.nome) == 600 and bool(re.search(r"ORIGINAL|STELLA|SPATEN|BUDWEISER", p.nome)),
        "MULTIPACK CERVEJA": lambda p: cerv(p) and _multipack(p.nome),
        "MULTIPACK DE CERVEJA": lambda p: cerv(p) and _multipack(p.nome),
        "CERVEJA ZERO": lambda p: cerv(p) and bool(re.search(r"\b(ZERO|CERO)\b", p.nome)),
        "CERVEJA ZERO ALCOOL": lambda p: cerv(p) and bool(re.search(r"\b(ZERO|CERO)\b", p.nome)),
        "REFRI ZERO": lambda p: p.categoria == "NAB" and bool(re.search(r"\b(ZERO|DIET|BLACK)\b", p.nome)),
        "RED BULL": lambda p: p.red_bull, "RED BULL LATA": lambda p: p.red_bull,
        "RED BULL SABORES": lambda p: p.red_bull and not re.search(r"RED BULL BR LATA 250", p.nome),
        "BEATS": lambda p: "BEATS" in p.nome,
        "GATORADE": lambda p: "GATORADE" in p.nome, "H2OH": lambda p: "H2OH" in p.nome,
        # Match = linha Beats Drinks (na base os produtos estão como "Beats")
        "MATCH": lambda p: "BEATS" in p.nome, "MATCH LONG NECK": lambda p: "BEATS" in p.nome and ln(p),
        "MEGA BRANDS": None,   # grupo que só a revenda sabe
    }
    for chave in (a, base, base.split(" (")[0]):
        if chave in regras:
            f = regras[chave]
            return [] if f is None else [p.cod for p in produtos if f(p)]
    if base in _IND:
        return [p.cod for p in produtos if re.search(_IND[base], p.nome)]
    return [p.cod for p in produtos if _produto_bate(base, p)]


# ---------------------------------------------------------------- planilha de grupos (editável)
def produtos_para_regras(produtos: pd.DataFrame, vendas: pd.DataFrame | None = None) -> list[Prod]:
    from painel.calculo import _categoria_produto, MARCAS_RED_BULL
    cat = _categoria_produto(produtos)
    nomes = {}
    if vendas is not None and "desc_produto" in vendas.columns:      # nome completo (a base_produtos corta)
        nomes = dict(zip(vendas["cod_produto"], vendas["desc_produto"]))
    out = []
    for r in produtos.itertuples(index=False):
        nome = norm(nomes.get(r.cod) if len(str(nomes.get(r.cod, ""))) > len(str(r.nom_prod)) else r.nom_prod)
        rb = str(r.tipo_prod).strip().lower() == "nab e mkp" or str(r.nome_marca).strip().lower() in MARCAS_RED_BULL
        out.append(Prod(int(r.cod), nome, cat.get(int(r.cod)), bool(r.he), rb))
    return out


def atualizar_grupos(caminho: Path, alvos: dict[str, tuple[int, str]], produtos: list[Prod]) -> dict[str, set[int]]:
    """Lê grupos_tarefas.xlsx e acrescenta os alvos novos com a sugestão automática.
    alvos: alvo -> (qtd de tarefas, exemplo). Linhas existentes não são mexidas (o usuário pode ter corrigido)."""
    cols = ["Alvo", "Códigos", "Produtos", "Origem", "Tarefas", "Exemplo"]
    atual = pd.read_excel(caminho, dtype=str).fillna("") if caminho.exists() else pd.DataFrame(columns=cols)
    atual = atual.reindex(columns=cols, fill_value="")
    nomes = {p.cod: p.nome for p in produtos}
    def _linha(alvo, n, ex):
        cods = sugerir_codigos(alvo, produtos)
        return {"Alvo": alvo, "Códigos": ", ".join(map(str, cods)),
                "Produtos": " | ".join(nomes[c].title() for c in cods[:40]) + (" | ..." if len(cods) > 40 else ""),
                "Origem": "automático" if cods else "PREENCHER", "Tarefas": str(n), "Exemplo": ex}
    # linhas ainda em branco (PREENCHER, sem códigos) ganham a sugestão se agora existir uma
    mudou = False
    for i, r in atual.iterrows():
        if r["Origem"] == "PREENCHER" and not re.search(r"\d", str(r["Códigos"])):
            nova = _linha(r["Alvo"], r["Tarefas"], r["Exemplo"])
            if nova["Origem"] != "PREENCHER":
                atual.loc[i] = nova
                mudou = True
    conhecidos = set(atual["Alvo"].map(norm))
    novos = []
    for alvo, (n, ex) in sorted(alvos.items(), key=lambda x: -x[1][0]):
        if alvo in conhecidos:
            continue
        novos.append(_linha(alvo, n, ex))
    if novos or mudou or not caminho.exists():
        tab = pd.concat([atual, pd.DataFrame(novos, columns=cols)], ignore_index=True)
        _salvar_grupos(caminho, tab)
        atual = tab
    mapa = {}
    for r in atual.itertuples(index=False):
        cods = {int(x) for x in re.findall(r"\d+", str(r[1]))}
        mapa[norm(r[0])] = cods
    return mapa


def _salvar_grupos(caminho: Path, tab: pd.DataFrame) -> None:
    from openpyxl.styles import Font, PatternFill
    with pd.ExcelWriter(caminho, engine="openpyxl") as w:
        tab.to_excel(w, index=False, sheet_name="Grupos")
        ws = w.sheets["Grupos"]
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F4E79")
        for col, larg in zip("ABCDEF", (42, 40, 90, 13, 9, 80)):
            ws.column_dimensions[col].width = larg
        amarelo = PatternFill("solid", fgColor="FFF2CC")
        for row in ws.iter_rows(min_row=2):
            if row[3].value == "PREENCHER":
                for c in row:
                    c.fill = amarelo
        ins = w.book.create_sheet("Como usar")
        for t in ["Cada linha liga o produto ou grupo citado nas tarefas (coluna Alvo) aos códigos de produto da base.",
                  "Códigos: os códigos dos produtos que valem para a tarefa, separados por vírgula.",
                  "Linhas em amarelo (PREENCHER) não têm sugestão: as tarefas delas ficam 'sem regra' até você preencher.",
                  "Pode corrigir qualquer linha; o gerar.py não mexe nas linhas que já existem, só acrescenta alvos novos.",
                  "Para refazer a sugestão automática de uma linha, apague a linha e rode o gerar.py.",
                  "Produtos: só para conferência (nome dos códigos quando a linha foi criada)."]:
            ins.append([t])
        ins.column_dimensions["A"].width = 120


# ---------------------------------------------------------------- avaliação
def avaliar(tarefas: pd.DataFrame, vendas_dia: pd.DataFrame, grupos: dict[str, set[int]],
            historico: pd.DataFrame | None, dia: date, mes: pd.DataFrame | None = None) -> pd.DataFrame:
    """Uma linha por tarefa com status (1 feita, 0 não feita, -1 sem regra) e o progresso em texto.
    vendas_dia: pedidos válidos lançados no dia (cod_cliente, cod_produto, quant_venda, valor_liquido_item)."""
    compras, itens = {}, {}
    v = vendas_dia.assign(numero_pedido=vendas_dia["numero_pedido"] if "numero_pedido" in vendas_dia.columns else "",
                          desc_produto=vendas_dia["desc_produto"] if "desc_produto" in vendas_dia.columns
                          else vendas_dia["cod_produto"].astype(str))
    for c, g in v.groupby("cod_cliente"):
        compras[int(c)] = g.groupby("cod_produto").agg(cx=("quant_venda", "sum"), rs=("valor_liquido_item", "sum"))
        itens[int(c)] = g
    # compras do mês antes do dia (compras_mes.xlsx): produto já comprado no mês não conta de novo nas tarefas
    # de caixas, SKUs distintos, qualquer SKU e SKU novo (nas de R$ o valor continua somando)
    ja_mes: dict[int, set[int]] = {}
    if mes is not None and len(mes):
        for c, g in mes[mes["data"] < dia].groupby("cliente"):
            ja_mes[int(c)] = set(g["cod"].astype(int))
    hist = {}
    if historico is not None and len(historico):
        for c, g in historico.groupby("cliente"):
            hist[int(c)] = g[["cod", "data"]]

    def fmt(v):
        return f"{v:,.0f}".replace(",", ".")

    def evid(pdv, cods=None):
        """Pedidos e produtos do dia que validaram a tarefa: 'Pedido 123: 2 cx PRODUTO (R$ 150,00); ...'."""
        g = itens.get(int(pdv))
        if g is None:
            return "", ""
        if cods is not None:
            g = g[g["cod_produto"].isin(cods)]
        g = g.groupby(["numero_pedido", "cod_produto", "desc_produto"], as_index=False).agg(
            cx=("quant_venda", "sum"), rs=("valor_liquido_item", "sum"))
        peds = sorted({str(x) for x in g["numero_pedido"] if str(x)})
        rs = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        partes = [f"Pedido {x.numero_pedido}: {fmt(x.cx)} cx {x.desc_produto} (cód {x.cod_produto}, R$ {rs(x.rs)})"
                  for x in g.itertuples(index=False)]
        return "; ".join(partes), ", ".join(peds)

    def decidir(r):
        """(status, progresso, códigos que valem como evidência ou None = qualquer produto; [] = sem evidência)."""
        reg = ler_enunciado(r.texto, r.qsol)
        ja = float(r.qcomp) if pd.notna(r.qcomp) else 0.0
        comp = compras.get(int(r.pdv))
        qualquer_produto = reg.tipo == "qualquer" and reg.alvo == "QUALQUER PRODUTO"
        cods = grupos.get(norm(reg.alvo)) if reg.tipo != "sem_regra" else None
        if r.completa:
            return 1, "completa na planilha", []
        if reg.tipo == "sem_regra":
            return -1, "enunciado não reconhecido", []
        if not qualquer_produto and not cods:
            return -1, f"sem produtos para '{reg.alvo}' na grupos_tarefas.xlsx", []
        if qualquer_produto:
            ok = comp is not None and len(comp) > 0
            return int(ok), ("comprou no dia" if ok else "sem pedido no dia"), None
        do_alvo = comp.loc[comp.index.isin(cods)] if comp is not None else None
        repetidos = set()
        if do_alvo is not None and reg.tipo != "reais":
            repetidos = set(do_alvo.index) & ja_mes.get(int(r.pdv), set())
            do_alvo = do_alvo.loc[~do_alvo.index.isin(repetidos)]
        excl[0] = repetidos
        n_cx = float(do_alvo["cx"].sum()) if do_alvo is not None else 0.0
        n_rs = float(do_alvo["rs"].sum()) if do_alvo is not None else 0.0
        n_sku = int((do_alvo["cx"] > 0).sum()) if do_alvo is not None else 0
        cods = set(cods) - repetidos
        if reg.tipo == "caixas":
            tot = ja + n_cx; return int(tot >= reg.meta - 1e-9), f"{fmt(tot)}/{fmt(reg.meta)} cx", cods
        if reg.tipo == "skus":
            tot = ja + n_sku; return int(tot >= reg.meta), f"{fmt(tot)}/{fmt(reg.meta)} SKUs", cods
        if reg.tipo == "reais":
            tot = ja + n_rs; return int(tot >= reg.meta - 1e-9), f"R$ {fmt(tot)}/{fmt(reg.meta)}", cods
        if reg.tipo == "qualquer":
            return int(n_sku > 0), f"{n_sku} SKU(s) no dia", cods
        # novo_sku
        vendidos = set(do_alvo.index[do_alvo["cx"] > 0]) if do_alvo is not None else set()
        h = hist.get(int(r.pdv))
        recentes = set(h.loc[h["data"] >= dia - timedelta(days=reg.dias), "cod"]) if h is not None else set()
        novos = vendidos - recentes
        return (int(len(novos) > 0), f"{len(novos)} SKU(s) novo(s)" + ("" if historico is not None else " (sem histórico)"),
                novos)

    st, pr, ev, ped = [], [], [], []
    excl = [set()]
    nome_prod = dict(zip(v["cod_produto"], v["desc_produto"]))
    for r in tarefas.itertuples(index=False):
        excl[0] = set()
        s_, p_, cods = decidir(r)
        st.append(s_); pr.append(p_)
        if r.completa:
            e, pd_ = "marcada como Completa na planilha de tarefas", ""
        elif cods is None or len(cods):
            e, pd_ = evid(r.pdv, cods)
            ja = float(r.qcomp) if pd.notna(r.qcomp) else 0.0
            if ja and s_ >= 0 and not p_.startswith(("comprou", "sem pedido")) and "novo" not in p_:
                e = f"QTD Já Comprada na planilha: {fmt(ja)}" + ("; " + e if e else "")
        else:
            e, pd_ = "", ""
        if excl[0] and not r.completa:
            e = (e + "; " if e else "") + "Não contam (já comprados no mês): " +                 ", ".join(f"{nome_prod.get(c, c)} (cód {c})" for c in sorted(excl[0]))
        ev.append(e); ped.append(pd_)
    return tarefas.assign(st=st, pr=pr, ev=ev, pedidos=ped)


def alvos(tarefas: pd.DataFrame) -> dict[str, tuple[int, str]]:
    """Produtos/grupos citados nas tarefas: alvo -> (qtd de tarefas, exemplo de texto)."""
    out: dict[str, list] = {}
    for texto, qsol in zip(tarefas["texto"], tarefas["qsol"]):
        reg = ler_enunciado(texto, qsol)
        if reg.tipo == "sem_regra" or reg.alvo == "QUALQUER PRODUTO":
            continue
        a = norm(reg.alvo)
        x = out.setdefault(a, [0, str(texto)])
        x[0] += 1
    return {a: (n, ex) for a, (n, ex) in out.items()}


def avaliar_dia(tarefas: pd.DataFrame, vendas: pd.DataFrame, produtos: pd.DataFrame, arq_grupos: Path,
                historico: pd.DataFrame | None, ref: date, mes: pd.DataFrame | None = None) -> pd.DataFrame | None:
    """Tarefas da visita do dia avaliadas pelo enunciado (st 1 feita, 0 não, -1 sem regra)."""
    from painel.calculo import dia_das_tarefas, vendas_lancadas_no_dia
    dia = dia_das_tarefas(tarefas, ref)
    if dia is None:
        return None
    t = tarefas[tarefas["visita"] == dia].reset_index(drop=True)
    grupos = atualizar_grupos(arq_grupos, alvos(tarefas), produtos_para_regras(produtos, vendas))
    return avaliar(t, vendas_lancadas_no_dia(vendas, dia), grupos, historico, dia, mes)
