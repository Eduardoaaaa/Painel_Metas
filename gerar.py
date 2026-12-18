"""Gera o index.html criptografado do painel Resumo Ao Vivo.

Uso:  python gerar.py [--pasta .] [--saida index.html]
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

from painel.calculo import _categoria_produto, _validas, ajustar_entregas, calendario_padrao, itens_do_dia, montar_dados, proxima_entrega, venda_mkp
from painel.cripto import cifrar, pacote_usuarios
from painel.dados import (completar_volume, escrever_calendario, ler_fatores, ler_calendario, ler_equipe, ler_estoque, ler_metas, ler_metas_gv, ler_p2,
                          ler_compras_mes, ler_historico, ler_notas_mes, ler_produtos, ler_tarefas, ler_usuarios, ler_vendas)
from painel.tarefas import avaliar_dia
from painel import evidencias, score5 as s5
from painel.perfis import escopo_do_usuario, recorte

MARCADOR = "/*__PAYLOAD__*/null"
# dados que não aparecem no painel: não vão para a página publicada
FORA_DO_PAINEL = ("marcas", "canais", "risco", "avisos")
TEMPLATE = Path(__file__).parent / "painel" / "template.html"


def obter_senha(pasta: Path) -> str:
    arq = pasta / "senha.txt"
    if arq.exists():
        senha = arq.read_text(encoding="utf-8").strip()
        if senha:
            return senha
    senha = getpass.getpass("Senha do painel: ").strip()
    if not senha:
        sys.exit("Senha vazia.")
    return senha


def obter_calendario(pasta: Path, prox: date | None) -> list[date]:
    arq = pasta / "calendario.xlsx"
    if not arq.exists():
        ref = prox or date.today()
        escrever_calendario(arq, calendario_padrao(ref.year, ref.month))
        print(f"! calendario.xlsx criado com segunda a sexta de {ref:%m/%Y}. "
              "Apague os feriados e rode de novo se precisar.")
    return ler_calendario(arq)


def fmt(v: float | None, unidade: str) -> str:
    if v is None:
        return "—"
    if unidade == "R$":
        return f"R$ {v:,.0f}".replace(",", ".")
    if unidade == "pts":
        return f"{v:,.0f} pts".replace(",", ".")
    return f"{v:,.1f} HL".replace(",", "X").replace(".", ",").replace("X", ".")


def pacote_multi(arq, salt, vendas, produtos, metas, equipe, dias, atualizado, p2, gv, estoque, tarefas, score=None) -> dict:
    """usuarios.xlsx: cada login abre só o recorte do seu perfil."""
    try:
        usuarios = ler_usuarios(arq)
    except ValueError as e:
        sys.exit(str(e))
    if usuarios.empty:
        sys.exit("usuarios.xlsx sem nenhum usuário.")
    lista = [dict(r._asdict(), escopo=escopo_do_usuario(r.perfil, r.acesso)) for r in usuarios.itertuples(index=False)]
    recortes = {}
    for esc in dict.fromkeys(u["escopo"] for u in lista):
        est = estoque
        if esc == "mkp" and estoque is not None:
            cat = _categoria_produto(produtos)
            est = estoque[estoque["cod"].map(lambda c: cat.get(c) in ("MKP", "NAB e MKP"))]
        try:
            recortes[esc] = recorte(esc, vendas, produtos, metas, equipe, dias, atualizado, p2=p2, gv=gv, estoque=est,
                                    tarefas=tarefas, score5=score)
        except ValueError as e:
            donos = ", ".join(u["login"] for u in lista if u["escopo"] == esc)
            sys.exit(f"usuarios.xlsx ({donos}): {e}")
    print(f"Acesso por usuário: {len(lista)} login(s), {len(recortes)} recorte(s)")
    for u in lista:
        fraca = "  ! senha curta (use 8+ caracteres)" if len(u["senha"]) < 8 else ""
        print(f"  {u['login']:16} {u['perfil']:10} {u['escopo']}{fraca}")
    return pacote_usuarios(recortes, lista, salt)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pasta", default=".", help="pasta com as bases (padrão: atual)")
    ap.add_argument("--saida", default="index.html")
    args = ap.parse_args()
    pasta = Path(args.pasta)

    arq_vendas = pasta / "base_vendas.csv"
    vendas = ler_vendas(arq_vendas)
    # itens aguardando alocação vêm do CORA com volume 0: o HL sai do fator hecto
    arq_fat = pasta / "01.20.11.csv"
    vendas, sem_fator = completar_volume(vendas, ler_fatores(arq_fat) if arq_fat.exists() else {})
    if sem_fator:
        print(f"! {sem_fator} item(ns) aguardando alocação sem volume: " + ("produto sem fator no 01.20.11.csv."
              if arq_fat.exists() else "01.20.11.csv não encontrado. O HL do dia está menor que o real."))
    produtos = ler_produtos(pasta / "base_produtos.xlsx")
    metas = ler_metas(pasta / "metas.xlsx")
    gv = ler_metas_gv(pasta / "metas.xlsx")
    equipe = ler_equipe(pasta / "equipe_de_vendas.xlsx")
    arq_p2 = pasta / "volume_P2.xlsx"
    p2 = ler_p2(arq_p2) if arq_p2.exists() else None
    if p2 is None:
        print("! volume_P2.xlsx não encontrado: NAB Zero P2 e Pepsi P2 ficam sem a venda do dia.")
    arq_estoque = pasta / "estoque_dia.csv"
    estoque = ler_estoque(arq_estoque) if arq_estoque.exists() else None
    if estoque is None:
        print("! estoque_dia.csv não encontrado: distribuição sem % do estoque e sem a lista de produtos sem venda.")
    # compras_mes.xlsx (aceita também compas_mes.xlsx): notas do mês, usadas nas tarefas e no Score 5
    arq_mes = next((pasta / n for n in ("compras_mes.xlsx", "compas_mes.xlsx") if (pasta / n).exists()), None)
    notas = ler_notas_mes(arq_mes) if arq_mes else None
    # tarefas.xlsx (aceita também o nome terafas.xlsx)
    arq_tarefas = next((pasta / n for n in ("tarefas.xlsx", "terafas.xlsx") if (pasta / n).exists()), None)
    tarefas = None
    if arq_tarefas:
        arq_hist = pasta / "historico_compras.xlsx"
        if arq_hist.exists():
            print("Lendo historico_compras.xlsx (a primeira leitura demora ~1 min; depois fica guardada)...")
            historico = ler_historico(arq_hist)
        else:
            historico = None
            print("! historico_compras.xlsx não encontrado: tarefas 'sem compra há N meses' contam qualquer SKU novo.")
        # produto já comprado no mês não conta de novo
        mes = ler_compras_mes(arq_mes, notas) if arq_mes else None
        if mes is None:
            print("! compras_mes.xlsx não encontrado: produto já comprado no mês pode contar de novo nas tarefas.")
        atual_base = datetime.fromtimestamp(arq_vendas.stat().st_mtime)
        tarefas = avaliar_dia(ler_tarefas(arq_tarefas), vendas, produtos, pasta / "grupos_tarefas.xlsx",
                              historico, atual_base.date(), mes)
    else:
        print("! tarefas.xlsx não encontrado: painel sem as tarefas do dia.")
    dias = obter_calendario(pasta, proxima_entrega(vendas))
    original = vendas
    vendas, mudou = ajustar_entregas(vendas, dias)
    for de, para in sorted(mudou.items()):
        v = _validas(original)
        v = v[v["data_entrega"] == de]
        if len(v):
            print(f"! {v['numero_pedido'].nunique()} pedido(s) com entrega em {de:%d/%m}, dia sem entrega no calendario.xlsx:"
                  f" contados em {para:%d/%m} ({fmt(v['valor_liquido_item'].sum(), 'R$')}).")
    atualizado = datetime.fromtimestamp(arq_vendas.stat().st_mtime)

    dados = montar_dados(vendas, produtos, metas, equipe, dias, atualizado, p2=p2, gv=gv, estoque=estoque,
                         tarefas=tarefas)
    # Score 5: base fechada + Planificador Portfolio
    score, arq_s5, arq_pf = None, pasta / "SCORE5.xlsx", pasta / "PlanificPortfolio.xlsx"
    if arq_s5.exists():
        if not arq_pf.exists():
            print("! PlanificPortfolio.xlsx não encontrado: Score 5 só com o faturamento, sem o portfólio ideal.")
        score = s5.montar(s5.ler_score5(arq_s5), s5.ler_portfolio(arq_pf) if arq_pf.exists() else {}, notas,
                          _validas(vendas), produtos, proxima_entrega(vendas), dias, estoque)
        dados["score5"] = score
    arq_salt = pasta / ".painel_salt"
    if not arq_salt.exists():
        arq_salt.write_bytes(os.urandom(16))
    arq_usuarios = pasta / "usuarios.xlsx"
    if arq_usuarios.exists():
        payload = pacote_multi(arq_usuarios, arq_salt.read_bytes(), vendas, produtos, metas, equipe, dias, atualizado,
                               p2, gv, estoque, tarefas, score)
    else:
        senha = obter_senha(pasta)
        publico = {k: v for k, v in dados.items() if k not in FORA_DO_PAINEL}
        payload = cifrar(publico, senha, salt=arq_salt.read_bytes())

    arq_avisos = pasta / "avisos.txt"
    linhas = [f"Avisos da base - gerado em {datetime.now():%d/%m/%Y %H:%M}",
              f"Base de vendas: {dados['atualizado_em']}", ""]
    linhas += [f"- {a}" for a in dados["avisos"]] or ["Nenhum aviso. Base consistente."]
    arq_avisos.write_text("\n".join(linhas) + "\n", encoding="utf-8")

    html = TEMPLATE.read_text(encoding="utf-8")
    if MARCADOR not in html:
        sys.exit("Template sem marcador de dados.")
    Path(args.saida).write_text(html.replace(MARCADOR, json.dumps(payload)), encoding="utf-8")

    pe = dados["proxima_entrega"]
    print(f"Próxima entrega: {datetime.fromisoformat(pe):%d/%m/%Y}" if pe else "Próxima entrega: —")
    print(f"Base atualizada em {dados['atualizado_em']} | ritmo esperado {dados['ritmo']:.0%} "
          f"| {dados['dias_restantes']} dia(s) restante(s)")
    for nome, k in dados["kpis"].items():
        pct = f"{k['pct']:.0%}" if k["pct"] is not None else "—"
        if k.get("inverso"):
            print(f"  {nome:16} {k['dentro']} de {k['total']} vendedores na meta")
            continue
        if k["meta"] is None:
            continue
        print(f"  {nome:11} {pct:>5}  meta {fmt(k['meta'], k['unidade'])}  real {fmt(k['real'], k['unidade'])}"
              f"  dia +{fmt(k['dia'], k['unidade'])}  falta {fmt(k['falta'], k['unidade'])}")
    d = dados["dia"]
    sku, est = dados["sku"], dados["estoque"]
    if est:
        n_mkp = sum(1 for e in est if e["categoria"] == "MKP")  # sem Red Bull
        vendidos = {i["cod"] for i in dados["itens"]}
        sem = sum(1 for e in est if e["saldo"] > 0 and e["cod"] not in vendidos)
        print(f"  SKUs (sem MKP): {sku['total']} de {len(est) - n_mkp} liberados | MKP {sku['mkp']} de {n_mkp} | "
              f"{sem} em estoque sem venda")
    mkp = venda_mkp(itens_do_dia(vendas, produtos, p2))
    nomes = {v["setor"]: v["nome"] for v in dados["vendedores"]}
    if mkp["setores"]:
        print("  Mais MKP no dia: " + " | ".join(f"{x['setor']} {nomes.get(x['setor'], '')} {fmt(x['rs'], 'R$')}"
                                                  for x in mkp["setores"][:3]))
        x = mkp["produtos"][0]
        print(f"  Produto MKP mais vendido: {x['produto']} ({x['qtd']:.0f} un, {fmt(x['rs'], 'R$')})")
    top = sorted((v for v in dados["vendedores"] if v["mesa"] != "OUTROS"), key=lambda v: -v["sku"]["total"])[:3]
    if top:
        print("  Mais SKUs: " + " | ".join(f"{v['setor']} {v['nome']} {v['sku']['total']}" for v in top))
    tar = dados.get("tarefas")
    if tar:
        tl = tar["linhas"]
        t_tot, t_f = sum(x["t"] for x in tl), sum(x["f"] for x in tl)
        sem = len(tl) - t_tot
        print(f"  Tarefas da visita de {datetime.fromisoformat(tar['dia']):%d/%m}: {t_f} de {t_tot} feitas "
              f"({t_f / t_tot:.0%}) em {len({(x['s'], x['c']) for x in tl})} PDVs" if t_tot else "  Tarefas: nenhuma avaliada no dia")
        if sem:
            print(f"! {sem} tarefa(s) sem regra: preencha os produtos em amarelo na grupos_tarefas.xlsx")
    if tarefas is not None:
        clientes = dict(zip(vendas["cod_cliente"].astype(int), vendas["nome_fantasia"]))             if "nome_fantasia" in vendas.columns else {}
        reg = evidencias.registrar(pasta, tarefas, nomes, clientes)
        if reg:
            arq_ev, novas = reg
            abertas = int((novas["Situação na planilha"] == "Em aberto na planilha").sum())
            pts = f"{novas['Pontos'].sum():,.0f}".replace(",", ".")
            print(f"  Evidências: {len(novas)} tarefa(s) feita(s), {pts} pts no dia -> {arq_ev.name}" + (f" ({abertas} ainda em aberto na planilha de tarefas)" if abertas else ""))
    if score:
        cs = score["clientes"]
        meta, f, ped = (sum(c[k] for c in cs) for k in "mfp")
        print(f"  Score 5: {len(cs)} clientes | cerveja {fmt(f + ped, 'R$')} de {fmt(meta, 'R$')} ({(f + ped) / meta:.0%})"
              f" | {sum(c['f'] + c['p'] >= c['m'] for c in cs)} bateram a meta | portfólio ideal {sum(map(s5.ideal, cs))}")
        if score["sem_nota"]:
            ds = [date.fromisoformat(x) for x in score["sem_nota"]]
            print(f"! Score 5: faltam as notas de {min(ds):%d/%m} a {max(ds):%d/%m}. Atualize o {arq_mes.name if arq_mes else 'compras_mes.xlsx'}:"
                  " o faturamento está menor que o real.")
    print(f"  Dia: {fmt(d['rs'], 'R$')} | {fmt(d['hl'], 'HL')} | {d['pedidos']} pedidos | {d['clientes']} clientes")
    for a in dados["avisos"]:
        print(f"! {a}")
    print(f"Avisos salvos em {arq_avisos}")
    print(f"OK -> {args.saida}")


if __name__ == "__main__":
    main()
