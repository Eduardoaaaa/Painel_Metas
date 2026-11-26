# Painel Resumo Ao Vivo — Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Script `gerar.py` que lê as bases locais e gera um `index.html` criptografado com o painel de metas (Cerveja/NAB em HL, MKP em R$) com abertura até cliente/produto.

**Architecture:** Python faz toda a regra de negócio e produz um JSON; o JSON é cifrado (AES-GCM + PBKDF2) e embutido num template HTML. A página, sem dependências externas, pede a senha, decifra com a Web Crypto API e renderiza.

**Tech Stack:** Python 3.11, pandas, openpyxl, cryptography, pytest; HTML/CSS/JS puro.

**Spec:** `docs/superpowers/specs/2026-11-26-painel-vendas-design.md`

## Global Constraints

- Entradas (`*.csv`, `*.xlsx`, `acesso_cora.json`, `senha.txt`, `~$*`) nunca vão para o Git.
- CSV de vendas: `sep=';'`, `encoding='latin1'`, `decimal=','`, `thousands='.'`.
- Venda válida: tipo movimento `VENDA`; situação ≠ `CANCELADO`, `REJEITADO`; só a menor `Data entrega` entre válidas.
- Cerveja TT → HL Cerveja; NAB → HL NAB; MKP → R$ MKP; marca Red Bull/Redbull (case-insensitive) → HL NAB **e** R$ MKP.
- Projetado = REAL + Dia; % = Projetado/META; Falta = max(META − Projetado, 0).
- Dias de entrega: lidos de `calendario.xlsx` (coluna `Data`); se ausente, o gerador cria modelo seg–sáb do mês da próxima entrega e avisa. Cor: verde ≥ ritmo; amarelo ≥ 0,9·ritmo; vermelho abaixo.
- Pedidos bloqueados contam no dia e aparecem em "Pedidos em risco".
- Página sem recursos externos (nada de CDN); textos em português.
- Saída: `index.html` na raiz.

## Review Focus

- Colunas com acento lidas em latin1: acessar colunas por nome normalizado (sem acento, minúsculas), não por índice → teste `test_normaliza_colunas`.
- Base vazia ou só com cancelados: painel gera com Dia = 0 e aviso "sem pedidos para a próxima entrega", sem quebrar → `test_base_sem_validas`.
- Linhas finais em branco/linha sem tipo movimento no CSV: ignoradas → `test_linhas_vazias_ignoradas`.
- Valores com milhar ("1.278,00") lidos como 1278.0 → `test_valor_com_milhar`.
- META = 0 para algum vendedor: % mostrado como "—", sem divisão por zero → `test_meta_zero`.

---

### Task 1: Leitura das entradas

**Files:**
- Create: `painel/__init__.py`, `painel/dados.py`, `requirements.txt`, `.gitignore`
- Test: `tests/test_dados.py` (fixtures geradas em `tmp_path`, nunca os arquivos reais)

**Interfaces:**
- Produces:
  - `normalizar(nome: str) -> str` — remove acento, minúsculas, troca não-alfanumérico por `_`, tira `_` das pontas.
  - `ler_vendas(caminho) -> pd.DataFrame` com colunas normalizadas; garante `data_entrega` como `date`; descarta linhas sem `desc_tipo_movimento`.
  - `ler_produtos(caminho) -> pd.DataFrame[cod:int, nom_prod, nome_marca, tipo_prod]`
  - `ler_metas(caminho) -> pd.DataFrame[kpi('CERVEJA'|'NAB'|'MKP'), cod:int, nome, mesa, nivel, gerente, meta:float, real:float]` — encontra blocos pela célula "KPI" (cabeçalho) e pelo nome do KPI na linha seguinte; `nome` com `strip()`.
  - `ler_equipe(caminho) -> pd.DataFrame[setor:int, dono, gerente, mesa]`

- [ ] **Step 1: testes** — `test_normaliza_colunas` (`"Cód. operação"` → `"cod_operacao"`, `"Valor líquido item"` → `"valor_liquido_item"`); `test_valor_com_milhar` (CSV latin1 com `1.278,00` → 1278.0); `test_linhas_vazias_ignoradas`; `test_ler_metas_tres_blocos` (planilha com linha vazia no topo, 3 blocos, 2 vendedores cada → 6 linhas, `kpi` correto, `real` lido).
- [ ] **Step 2:** `pytest tests/test_dados.py -v` → FAIL (módulo inexistente).
- [ ] **Step 3:** implementar `painel/dados.py`; `requirements.txt` = `pandas`, `openpyxl`, `cryptography`, `pytest`; `.gitignore` conforme Global Constraints + `__pycache__/`.
- [ ] **Step 4:** `pytest tests/test_dados.py -v` → PASS.
- [ ] **Step 5:** commit `feat: leitura das bases de vendas, produtos, metas e equipe`.

### Task 2: Regras de cálculo

**Files:**
- Create: `painel/calculo.py`
- Test: `tests/test_calculo.py` (DataFrames montados no teste)

**Interfaces:**
- Consumes: DataFrames da Task 1.
- Produces:
  - `proxima_entrega(vendas) -> date | None`
  - `itens_do_dia(vendas, produtos) -> pd.DataFrame` — válidos da próxima entrega, com colunas `categoria` (`'Cerveja'|'NAB'|'MKP'|None`), `hl_cerveja`, `hl_nab`, `rs_mkp`, `red_bull: bool`.
  - `calendario_padrao(ano, mes) -> list[date]` (seg–sáb, usado só para criar o modelo).
  - `ritmo(prox: date, dias: list[date]) -> float` — dias ≤ prox ÷ total.
  - `dias_restantes(prox: date, dias: list[date]) -> int` — dias > prox.
  - `montar_dados(vendas, produtos, metas, equipe, dias: list[date], atualizado_em: datetime) -> dict` — JSON do painel (também `mesas: {"MESA A": {kpis, dia}, "MESA B": {...}}`):
    ```
    {atualizado_em, proxima_entrega, ritmo, dias_restantes,
     kpis: {Cerveja|NAB|MKP: {meta, real, dia, projetado, pct, falta, necessario_dia, unidade}},
     dia: {rs, hl, pedidos, clientes, ticket},
     vendedores: [{setor, nome, mesa, gerente, kpis:{...mesmo formato}, dia:{rs,hl,pedidos,clientes}}],
     clientes: [{setor, cod, nome, rs, hl, pedidos, hl_cerveja, hl_nab, rs_mkp}],
     itens: [{setor, cliente, pedido, produto, marca, categoria, qtd, hl, rs, situacao}],
     marcas: [{marca, hl, rs}], canais: [{canal, rs, pedidos}],
     risco: [{tipo:'BLOQUEADO'|'CANCELADO'|'REJEITADO', setor, cliente, pedido, rs}],
     avisos: [str]}
    ```
    `pct = None` quando meta = 0. Setores fora das metas entram em `vendedores` com `nome` da equipe (ou "Outros"), `kpis` com `meta=None`. `risco` usa linhas VENDA da próxima entrega (cancelado/rejeitado incluídos).

- [ ] **Step 1: testes**
  - `test_proxima_entrega_ignora_agendados`: entregas 27/11 e 30/11 → só 27/11 somado.
  - `test_cancelado_e_rejeitado_fora`; `test_bloqueado_conta_e_vai_para_risco`.
  - `test_troca_bonificacao_fora`.
  - `test_red_bull_conta_em_nab_e_mkp`: item Red Bull tipo NAB, 0,5 HL, R$ 100 → `hl_nab=0.5`, `rs_mkp=100`; idem tipo MKP.
  - `test_projetado_pct_falta`: meta 100, real 60, dia 10 → projetado 70, pct 0.70, falta 30; real 120 → falta 0.
  - `test_meta_zero` → pct None.
  - `test_ritmo_novembro_2026`: calendário padrão de nov/2026, prox 27/11 → `ritmo == 23/25`, `dias_restantes == 2`.
  - `test_ritmo_com_feriado`: calendário sem 20/11 → `ritmo == 22/24`.
  - `test_kpis_por_mesa`: soma de vendedores da MESA A = `mesas["MESA A"]`.
  - `test_sabado_para_segunda`: só entregas em 30/11 → prox 30/11.
  - `test_base_sem_validas` → dia 0, aviso contém "sem pedidos".
  - `test_produto_sem_tipo_gera_aviso`; `test_setor_sem_meta_gera_aviso`.
- [ ] **Step 2:** `pytest tests/test_calculo.py -v` → FAIL.
- [ ] **Step 3:** implementar `painel/calculo.py`.
- [ ] **Step 4:** `pytest -v` → todos PASS.
- [ ] **Step 5:** commit `feat: regras de cálculo do painel`.

### Task 3: Criptografia + gerador

**Files:**
- Create: `painel/cripto.py`, `gerar.py`, `painel/template.html` (mínimo: placeholder `/*__PAYLOAD__*/` e tela de senha que decifra e mostra o JSON cru)
- Test: `tests/test_cripto.py`

**Interfaces:**
- Produces:
  - `cifrar(dados: dict, senha: str, iteracoes: int = 200_000) -> dict` → `{"salt","iv","ct","iter"}` em base64; PBKDF2-HMAC-SHA256, chave 256 bits, AES-GCM (tag no fim do `ct`, compatível com Web Crypto).
  - `decifrar(payload: dict, senha: str) -> dict` (para teste).
  - `gerar.py`: `python gerar.py [--pasta .] [--saida index.html]`; senha de `senha.txt` ou `getpass`; imprime resumo (próxima entrega, KPIs total, nº avisos e avisos).
- [ ] **Step 1:** `test_cifra_decifra_roundtrip`; `test_senha_errada_falha` (levanta `InvalidTag`); `test_payload_nao_contem_texto_claro` (nome de cliente não aparece no JSON cifrado).
- [ ] **Step 2:** FAIL → **Step 3:** implementar → **Step 4:** `pytest -v` PASS.
- [ ] **Step 5:** rodar `python gerar.py` nas bases reais, abrir `index.html`, digitar senha → JSON aparece; senha errada → "Senha incorreta".
- [ ] **Step 6:** commit `feat: geração do index.html criptografado`.

### Task 4: Interface do painel

**Files:**
- Modify: `painel/template.html`

Abas Geral / Mesa A / Mesa B, cada uma com seus 3 cards e tabela. Modo TV (`?tv` na URL): fontes grandes, sem filtros/cliques, rotação de abas a cada 30 s, `location.reload()` a cada 5 min; se não houver chave lembrada, pede senha uma vez. Layout conforme spec §5: cabeçalho (próx. entrega, atualizado), filtros Gerente/Mesa/Vendedor (recalculam cards somando vendedores filtrados), 3 cards de KPI com barra e cor pelo ritmo, faixa do dia, tabela de vendedores agrupada por gerente/mesa e ordenável, clique em vendedor → clientes, clique em cliente → itens; marcas e canais em barras HTML/CSS; Pedidos em risco; Avisos. Formatação `pt-BR` (`Intl.NumberFormat`), HL com 1 casa, R$ sem centavos nos cards. Responsivo: abaixo de 700px a tabela vira lista de cartões. Checkbox "lembrar neste aparelho" guarda a chave derivada (exportada JWK) em `localStorage`; botão "Sair" limpa.

- [ ] **Step 1:** implementar.
- [ ] **Step 2:** gerar com bases reais; verificar no navegador (desktop, 1920×1080 com `?tv`, e 375px): totais dos cards = resumo do terminal; drill-down vendedor → cliente → produto funciona; filtros alteram cards; sem erros no console.
- [ ] **Step 3:** commit `feat: interface do painel`.

### Task 5: README e publicação

**Files:**
- Create: `README.md` (instalação, rotina exportar → `python gerar.py` → commit/push, ativar GitHub Pages na branch `main` / raiz, troca de senha).

- [ ] **Step 1:** escrever README; `git status` confirma que nenhum csv/xlsx/json/senha está rastreado.
- [ ] **Step 2:** commit `docs: instruções de uso`.
