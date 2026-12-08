"""Base mensal de evidências das tarefas feitas (evidencias_tarefas_AAAA-MM.xlsx).

Cada vez que o gerar.py roda, as tarefas feitas na visita do dia entram na planilha do mês com os pedidos e
produtos que as validaram. As linhas do mesmo dia são refeitas (um pedido cancelado depois some da base);
os outros dias ficam como estão. Serve para contestar validações erradas junto à BEES / operação.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pandas as pd

COLUNAS = ["Data visita", "Setor", "Vendedor", "PDV", "Cliente", "Categoria", "Tarefa", "Tipo", "Id tarefa",
           "Pontos", "Progresso", "Pedido(s)", "Evidência (produtos do dia que validaram)", "Situação na planilha",
           "Registrado em"]
ABA = "Evidências"


def arquivo_do_mes(pasta: Path, dia: date) -> Path:
    return pasta / f"evidencias_tarefas_{dia:%Y-%m}.xlsx"


def _situacao(r) -> str:
    if getattr(r, "validada", False):
        return "Validada"
    if r.completa:
        return "Completa (não validada)"
    return "Em aberto na planilha"


def linhas_do_dia(avaliadas: pd.DataFrame, vendedores: dict[int, str], clientes: dict[int, str],
                  agora: datetime) -> pd.DataFrame:
    """Tarefas feitas (st == 1) no formato da planilha de evidências."""
    f = avaliadas[avaliadas["st"] == 1]
    tipo = {"MONTHLY_PRODUCT_COVERAGE": "Mensal", "PRODUCT_COVERAGE": "Diária"}
    rows = [{"Data visita": r.visita, "Setor": int(r.setor), "Vendedor": vendedores.get(int(r.setor), ""),
             "PDV": int(r.pdv), "Cliente": clientes.get(int(r.pdv), ""), "Categoria": r.categoria,
             "Tarefa": str(r.texto).strip(), "Tipo": tipo.get(str(getattr(r, "tipo_tarefa", "")), getattr(r, "tipo_tarefa", "")),
             "Id tarefa": getattr(r, "id_task", ""), "Pontos": float(getattr(r, "pontos", 0) or 0),
             "Progresso": r.pr, "Pedido(s)": getattr(r, "pedidos", ""),
             "Evidência (produtos do dia que validaram)": getattr(r, "ev", ""),
             "Situação na planilha": _situacao(r), "Registrado em": agora.strftime("%d/%m/%Y %H:%M")}
            for r in f.itertuples(index=False)]
    return pd.DataFrame(rows, columns=COLUNAS)


def registrar(pasta: Path, avaliadas: pd.DataFrame | None, vendedores: dict[int, str], clientes: dict[int, str],
              agora: datetime | None = None) -> tuple[Path, pd.DataFrame] | None:
    """Grava/atualiza a planilha do mês. Devolve (arquivo, linhas do dia) ou None se não há tarefas avaliadas."""
    if avaliadas is None or not len(avaliadas):
        return None
    agora = agora or datetime.now()
    dia = avaliadas["visita"].iloc[0]
    arq = arquivo_do_mes(pasta, dia)
    novas = linhas_do_dia(avaliadas, vendedores, clientes, agora)
    if arq.exists():
        antigas = pd.read_excel(arq, sheet_name=ABA, dtype={"Pedido(s)": str, "Id tarefa": str})
        antigas = antigas.reindex(columns=COLUNAS)
        antigas["Data visita"] = pd.to_datetime(antigas["Data visita"], dayfirst=True, errors="coerce").dt.date
        antigas = antigas[antigas["Data visita"] != dia]
        tab = pd.concat([antigas, novas], ignore_index=True) if len(antigas) else novas
    else:
        tab = novas
    tab = tab.fillna("").sort_values(["Data visita", "Setor", "PDV"], kind="stable").reset_index(drop=True)
    _salvar(arq, tab)
    return arq, novas


def _salvar(arq: Path, tab: pd.DataFrame) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    cab = PatternFill("solid", fgColor="1F4E79")
    branco = Font(bold=True, color="FFFFFF")
    tab = tab.copy()
    tab["Pontos"] = pd.to_numeric(tab["Pontos"], errors="coerce").fillna(0)
    # resumo: por vendedor e dia, e o total do mês
    res = tab.groupby(["Setor", "Vendedor"], as_index=False).agg(
        Tarefas=("Tarefa", "size"), Pontos=("Pontos", "sum"),
        Em_aberto=("Situação na planilha", lambda s: int((s == "Em aberto na planilha").sum())))
    res = res.rename(columns={"Em_aberto": "Feitas e ainda em aberto na planilha"}).sort_values("Pontos", ascending=False)
    dia = tab.pivot_table(index=["Setor", "Vendedor"], columns="Data visita", values="Pontos", aggfunc="sum",
                          fill_value=0)
    dia.columns = [pd.Timestamp(c).strftime("%d/%m") for c in dia.columns]
    dia = dia.reset_index()
    out = tab.copy()
    out["Data visita"] = pd.to_datetime(out["Data visita"]).dt.strftime("%d/%m/%Y")
    with pd.ExcelWriter(arq, engine="openpyxl") as w:
        out.to_excel(w, index=False, sheet_name=ABA)
        res.to_excel(w, index=False, sheet_name="Resumo por vendedor")
        dia.to_excel(w, index=False, sheet_name="Pontos por dia")
        for ws in w.book.worksheets:
            for c in ws[1]:
                c.font, c.fill = branco, cab
                c.alignment = Alignment(wrap_text=True, vertical="center")
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
        ws = w.sheets[ABA]
        for col, larg in zip("ABCDEFGHIJKLMNO", (11, 7, 20, 8, 28, 10, 60, 9, 10, 8, 16, 18, 90, 22, 16)):
            ws.column_dimensions[col].width = larg
        laranja = PatternFill("solid", fgColor="FCE4D6")
        for row in ws.iter_rows(min_row=2):
            row[6].alignment = row[12].alignment = Alignment(wrap_text=True, vertical="top")
            if row[13].value == "Em aberto na planilha":
                row[13].fill = laranja
        r = w.sheets["Resumo por vendedor"]
        for col, larg in zip("ABCDE", (8, 24, 10, 10, 22)):
            r.column_dimensions[col].width = larg
        w.sheets["Pontos por dia"].column_dimensions["B"].width = 24
        ins = w.book.create_sheet("Como usar")
        for t in ["Uma linha por tarefa que o painel considerou FEITA, com os pedidos e produtos do dia que a validaram.",
                  "O gerar.py atualiza esta planilha a cada execução: as linhas do dia da base são refeitas, os outros dias ficam.",
                  "Uma planilha por mês (evidencias_tarefas_AAAA-MM.xlsx). Guarde as dos meses anteriores.",
                  "Situação na planilha = o que a planilha de tarefas (tarefas.xlsx) dizia no momento: Validada, "
                  "Completa (não validada) ou Em aberto.",
                  "Em laranja: feita pelos pedidos, mas ainda em aberto na planilha de tarefas. São essas que podem "
                  "precisar de contestação.",
                  "Pedido(s) e Evidência: número do pedido, quantidade, produto, código e valor que cumpriram o enunciado.",
                  "Pontos: coluna Pontuação da planilha de tarefas."]:
            ins.append([t])
        ins.column_dimensions["A"].width = 120
