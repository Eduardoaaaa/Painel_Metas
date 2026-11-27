# Painel "Resumo Ao Vivo" — Design

Data: 26/11/2026

## 1. Intenção

A gerência precisa acompanhar ao longo do dia como a equipe de vendas está em relação às metas do mês:
**Cerveja e NAB em HL** e **MKP em R$**, com abertura até cliente e produto.

O usuário exporta manualmente a base de vendas do CORA (cerca de 30 em 30 minutos), roda um script
que gera o painel e faz o commit no GitHub. O GitHub Pages publica a página.

## 2. Objetivos, não-objetivos e anti-objetivos

**Objetivos**
- Mostrar, por vendedor, mesa, gerente e total: META, REAL faturado, venda do dia, projetado, % atingido e quanto falta, para Cerveja (HL), NAB (HL) e MKP (R$).
- Permitir detalhar gerente → mesa → vendedor → cliente → produto.
- Proteger os dados com senha, já que a página é pública e há nomes de clientes.
- Ser fácil de atualizar: exportar → `python gerar.py` → commit.

**Não-objetivos**
- Robô de exportação do CORA (descartado pelo usuário).
- Login individual por e-mail (pode vir depois migrando para Cloudflare Pages).
- Histórico de dias anteriores e edição de dados pelo painel.

**Anti-objetivos** (seria um fracasso mesmo funcionando)
- Contar a mesma venda duas vezes (REAL + base).
- Deixar dados de clientes, vendas ou metas legíveis no repositório público.
- Mostrar números errados em silêncio: toda inconsistência da base aparece como aviso.

## 3. Arquivos de entrada (ficam só no PC, fora do Git)

| Arquivo | Uso |
|---|---|
| `base_vendas.csv` | Pedidos não faturados. Separador `;`, codificação latin1, decimal `,`, milhar `.` |
| `base_produtos.xlsx` | `Cod`, `Nom_Prod`, `Nome Marca`, `Tipo Prod` (Cerveja TT / NAB / MKP) |
| `equipe_de_vendas.xlsx` | `Setor`, `Dono`, `Gerente`, `Mesa` |
| `metas.xlsx` | Três blocos (KPI CERVEJA, NAB, MKP) com `COD`, `NOME`, `MESA`, `NIVEL RN`, `GERENTE`, `META`, `REAL` |
| `01.20.11.csv` | Não usado (a base já traz o volume em HL por item) |
| `acesso_cora.json` | Não usado; nunca vai para o Git |

O script localiza os blocos de `metas.xlsx` pela célula "KPI" e pelo nome do KPI na linha seguinte,
e não por posição fixa, para tolerar linhas inseridas.

## 4. Regras de cálculo

1. **Linhas válidas da base:** `Desc. tipo movimento = VENDA` e `Situação pedido` diferente de `CANCELADO` e `REJEITADO`.
2. **Próxima entrega:** é a menor `Data entrega` entre as linhas válidas. Só essa data entra na "venda do dia"; datas posteriores são pedidos agendados e ficam fora. Isso já cobre o sábado (no sábado a menor data será segunda).
3. **Categoria do item:** vem do `Tipo Prod` pelo código do produto.
   - Cerveja TT → soma HL em **Cerveja**.
   - NAB → soma HL em **NAB**.
   - MKP → soma R$ (`Valor líquido item`) em **MKP**.
   - **Red Bull** (marca "Red Bull"/"Redbull", sem diferenciar maiúsculas) conta **nos dois**: HL em NAB e R$ em MKP, qualquer que seja o `Tipo Prod`.
4. **Produto fora da base de produtos:** não entra nas metas, aparece em "Avisos" e entra só nos totais gerais de R$/HL.
5. **Por vendedor e KPI:** Projetado = REAL + Dia; % atingido = Projetado ÷ META; Falta = máx(META − Projetado, 0).
6. **Mesa, gerente e total:** soma dos vendedores (somas de META, REAL e Dia; o % é recalculado, não é média).
7. **Setores sem meta** (ex.: 997, 999): aparecem como "Outros" nos totais do dia, sem % de meta, e geram aviso.
8. **Dias de entrega (informados à mão):** o usuário lista as datas de entrega do mês em `calendario.xlsx` (coluna `Data`). O script gera um modelo com segunda a sábado se o arquivo não existir; o usuário apaga feriados e ajusta.
   **Necessário por dia:** Falta ÷ dias do calendário posteriores à próxima entrega. Se não sobrar dia, mostra só a falta.
9. **Ritmo esperado (para as cores):** dias do calendário até a próxima entrega, inclusive, ÷ total de dias do calendário. Verde: % atingido ≥ ritmo. Amarelo: entre 90% do ritmo e o ritmo. Vermelho: abaixo de 90% do ritmo.
10. **Nomes, mesa e gerente:** vêm de `metas.xlsx`. O `equipe_de_vendas.xlsx` é usado só para setores que não estão nas metas.
11. **Pedidos bloqueados** (decisão do Claude, a confirmar): entram na venda do dia e também aparecem destacados em "Pedidos em risco", porque podem não ser liberados.

## 5. O que a tela mostra

```
┌────────────────────────────────────────────────────────────────────┐
│ RESUMO AO VIVO   Próx. entrega: 27/11   Atualizado: 26/11 12:02      │
│ Filtros: Gerente ▾  Mesa ▾  Vendedor ▾                               │
├──────────────────────┬──────────────────────┬──────────────────────┤
│ CERVEJA (HL)         │ NAB (HL)             │ MKP (R$)             │
│ 78% ███████░░        │ 91% █████████░       │ 63% ██████░░░        │
│ Meta 11.0k Proj 8.6k │ Meta 4.3k  Proj 3.9k │ Meta 667k Proj 420k  │
│ Dia +312  Falta 2.4k │ Dia +140  Falta 0.4k │ Dia +9k  Falta 247k  │
├──────────────────────┴──────────────────────┴──────────────────────┤
│ Dia: R$ total · HL total · pedidos · clientes · ticket médio         │
├────────────────────────────────────────────────────────────────────┤
│ Tabela de vendedores (agrupada por gerente/mesa), ordenável:          │
│ Vendedor | Cerv %, falta, dia | NAB %, falta, dia | MKP %, falta, dia │
│  └─ clique → clientes do vendedor (R$, HL, pedidos do dia)            │
│       └─ clique → produtos do cliente (qtd, HL, R$, situação)         │
├──────────────────────────────┬─────────────────────────────────────┤
│ Venda do dia por marca       │ Venda do dia por canal (BEES app...) │
├──────────────────────────────┴─────────────────────────────────────┤
│ Pedidos em risco: bloqueados · cancelados/rejeitados (R$, cliente)   │
│ Avisos: produtos sem tipo · setores sem meta                         │
└────────────────────────────────────────────────────────────────────┘
```
Os números são ilustrativos. As cores seguem o % atingido (vermelho/amarelo/verde) em relação ao
ritmo esperado do mês.

**Separação por mesa:** além do total, Mesa A e Mesa B têm cada uma seus três cards de KPI e sua tabela de vendedores (abas Geral / Mesa A / Mesa B).

**Três formatos:**
- **TV da sala de vendas** (`index.html?tv`): tela cheia, fontes grandes, sem cliques; alterna sozinha entre Geral, Mesa A e Mesa B a cada 30 s; recarrega a cada 5 min para pegar a versão nova publicada. Usa "lembrar neste aparelho" para não pedir senha de novo.
- **PC:** layout completo com filtros e detalhamento até cliente/produto.
- **Celular:** mesmo conteúdo do PC, em uma coluna; tabelas viram cartões.

## 6. Abordagens consideradas

| Abordagem | Prós | Contras |
|---|---|---|
| **1. HTML estático criptografado no GitHub Pages** (escolhida) | Grátis, simples, rápido, funciona no celular, segue o fluxo do usuário | Uma senha única para todos |
| 2. A mesma página no Cloudflare Pages + Access | Login individual por e-mail | Conta e configuração extras |
| 3. App Streamlit | Python ponta a ponta | Dorme quando ninguém usa, menos flexível, dados no repositório |

O usuário escolheu a abordagem 1. A 2 fica como evolução futura sem reescrever o painel.

## 7. Como funciona (decidido)

- `gerar.py` (Python) lê as entradas, aplica as regras da seção 4 e monta um JSON com todos os níveis (totais, vendedores, clientes, itens do dia).
- O JSON é criptografado com **AES-GCM**, usando uma chave derivada da senha por **PBKDF2-SHA256** (com salt aleatório e muitas iterações), e embutido no `index.html` gerado a partir de um template.
- No navegador, a página pede a senha, descriptografa com a Web Crypto API e monta o painel. Uma senha errada mostra "senha incorreta".
- A senha do painel fica em `senha.txt` (fora do Git) ou é pedida no terminal se o arquivo não existir.
- **Saída:** `index.html` na raiz do repositório, publicado pelo GitHub Pages.
- **`.gitignore`:** `*.csv`, `*.xlsx`, `acesso_cora.json`, `senha.txt`, `~$*`.

## 8. Decisões do Claude (o usuário pode corrigir)

- Pedidos bloqueados contam no dia e também aparecem como risco (regra 4.11).
- A data/hora de "Atualizado" é a da última modificação do `base_vendas.csv`.
- O mês das metas é o da próxima entrega. O usuário atualiza `metas.xlsx` a cada mês.
- Os gráficos são feitos com HTML/CSS próprios, sem bibliotecas externas, então a página funciona sozinha.
- Opção "lembrar neste aparelho" na tela de senha (guarda a chave no navegador).
- O script imprime um resumo no terminal (totais e avisos) para conferência antes do commit.
- Os testes automatizados (pytest) cobrem as regras de cálculo da seção 4.

## 9. Fica a critério de quem implementar

- A estrutura exata do JSON, a organização do JS/CSS dentro do template e os detalhes visuais (fontes, espaçamentos), desde que sigam o layout da seção 5.
- O número de iterações do PBKDF2, desde que a abertura no celular continue abaixo de cerca de 2 segundos.

## 10. Revisão de 27/11/2026 (aprovada pelo usuário)

- **Faltas:** item de VENDA da próxima entrega com `Situação atend. item = FALTA` não será entregue: **sai da venda do dia** (não soma no projetado) e aparece no quadro "Faltas da próxima entrega" (cliente, vendedor, pedido, produto, qtd, HL, R$) com resumo por produto. A faixa do dia ganha o bloco "Faltas" (R$ e itens). O quadro aparece também na TV.
- **Vendedores (opção A):** a tabela única dá lugar a **um quadro por meta** (Cerveja HL, NAB HL, MKP R$), lado a lado, cada um com título e cor de identificação próprios. Em cada quadro: totais das mesas no topo, depois os vendedores ordenados do maior para o menor %, cada um com barra (marca do ritmo), % com ícone de status e quanto falta. Clique no vendedor abre clientes (PC/celular). A venda do dia por vendedor passa para o detalhe do vendedor.

## 11. Revisões de 27/11/2026 (aprovadas pelo usuário)

- **Metas extras:** Pontos Force (só o REAL da planilha, sem venda do dia), NAB Zero P2 e Pepsi P2 (HL; venda do dia dos produtos do `volume_P2.xlsx` soma no REAL; falta em pacotes de 0,12 HL, arredondada para cima).
- **Fora do painel:** venda por marca, venda por canal, pedidos em risco e faltas por produto. Os avisos da base vão para o arquivo local `avisos.txt`.
- **TV (`?tv`):** uma única tela fixa de resumo, sem rodízio — 6 blocos (% total, chip de status, barra com ritmo, quanto falta e % de cada mesa) e a faixa do dia. Montada em 1920×1080 e escalada ao navegador (Fire Stick/Silk informa ~960×540). Rolagem e teclas de navegação travadas. O detalhe fica no PC/celular.
- **TV com 2 painéis (pedido em 27/11):** `?tv` = resumo fixo (com escolha de mesa: geral, A, B ou rodízio); `?tv=detalhe` = painel anterior com vendedores (rodízio por mesa e metas principais/extras, ou fixo numa mesa). A escolha fica no link (`&mesa=`) e também numa barra que aparece ao mexer o cursor do controle.
