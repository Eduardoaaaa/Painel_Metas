"""Recortes do painel por perfil de usuário (o que cada login pode ver)."""
from __future__ import annotations

import pandas as pd

from painel import score5 as s5
from painel.calculo import _categoria_produto, montar_dados, proxima_entrega

# dados que não aparecem no painel: não vão para a página publicada
FORA_DO_PAINEL = ("marcas", "canais", "risco", "avisos")


def escopo_do_usuario(perfil: str, acesso: str) -> str:
    if perfil in ("diretoria", "tv"):
        return "tudo"
    if perfil == "gerente":
        return f"mesa:{acesso}"
    if perfil == "vendedor":
        return f"setor:{acesso}"
    return "mkp"


def recorte(escopo: str, vendas, produtos, metas, equipe, dias, atualizado, p2=None, gv=None, estoque=None,
            tarefas=None, score5=None) -> dict:
    """Monta o painel só com o que o escopo permite. A próxima entrega é sempre a da base inteira."""
    prox = proxima_entrega(vendas)
    if escopo == "tudo":
        v, m, e, g = vendas, metas, equipe, gv
    elif escopo.startswith("mesa:"):
        mesa = escopo[5:]
        setores = set(metas.loc[metas["mesa"] == mesa, "cod"]) | set(equipe.loc[equipe["mesa"] == mesa, "setor"])
        v, m = vendas[vendas["cod_setor"].isin(setores)], metas[metas["mesa"] == mesa]
        e = equipe[equipe["setor"].isin(setores)]
        g = gv[gv["mesa"] == mesa] if gv is not None else None
        if not len(m):
            raise ValueError(f"Mesa '{mesa}' não existe na planilha de metas")
    elif escopo.startswith("setor:"):
        setor = int(escopo[6:])
        v, m = vendas[vendas["cod_setor"] == setor], metas[metas["cod"] == setor]
        e, g = equipe[equipe["setor"] == setor], None
        if not len(m) and not len(e):
            raise ValueError(f"Setor {setor} não existe nas metas nem na equipe")
    elif escopo == "mkp":
        cat = _categoria_produto(produtos)
        cods = {c for c, k in cat.items() if k in ("MKP", "NAB e MKP")}  # meta MKP inclui Red Bull
        v, m, e, g = vendas[vendas["cod_produto"].isin(cods)], metas[metas["kpi"] == "MKP"], equipe, None
        if tarefas is not None:
            tarefas = tarefas[tarefas["categoria"] == "MKP"]
    else:
        raise ValueError(f"escopo desconhecido: {escopo}")
    dados = montar_dados(v, produtos, m, e, dias, atualizado, p2=p2, gv=g, estoque=estoque, prox=prox,
                         tarefas=tarefas)
    publico = {k: x for k, x in dados.items() if k not in FORA_DO_PAINEL}
    publico["escopo"] = escopo.split(":")[0]
    # Score 5 é só cerveja: não vai para o perfil MKP; gerente e vendedor levam só os seus clientes
    if score5 is not None and escopo != "mkp":
        publico["score5"] = s5.filtrar(score5, None if escopo == "tudo" else
                                       setores if escopo.startswith("mesa:") else {setor})
    return publico
