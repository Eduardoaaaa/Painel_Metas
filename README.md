# Resumo Ao Vivo — Painel de Vendas

Painel web para a gerência acompanhar, ao longo do dia, o atingimento das metas do mês por
vendedor, mesa e total: **Cerveja e NAB em HL** e **MKP em R$**. O detalhamento vai até cliente e produto.

A página publicada (`index.html`) é **criptografada**: os dados só aparecem depois de digitar a senha.
As bases (CSV/Excel) **nunca** vão para o GitHub.

## Instalação (uma vez)

1. Instale o Python 3.11 ou mais novo.
2. Na pasta do projeto, rode:
   ```
   pip install -r requirements.txt
   ```
3. Crie o arquivo `senha.txt` com a senha do painel, só a senha, numa linha. Ele não vai para o Git.
   Se o arquivo não existir, a senha é pedida toda vez que o script rodar.

## Arquivos que ficam na pasta (fora do Git)

| Arquivo | O que é |
|---|---|
| `base_vendas.csv` | Exportação do CORA (pedidos ainda não faturados) |
| `base_produtos.xlsx` | Código, nome, marca, **Tipo Prod** (Cerveja TT, NAB, MKP, NAB e Mkp) e **HE ?** (marque `HE` nos produtos que contam no Volume HE) |
| `equipe_de_vendas.xlsx` | Setor, vendedor, gerente, mesa |
| `metas.xlsx` | Blocos CERVEJA, NAB, MKP e FORCE com META e REAL (já faturado) por vendedor; blocos laterais VOLUME DE NAB ZERO P2, VOLUME DE PEPSI P2, DEVOLUÇÃO, CONTAS A RECEBER, VOLUME HE e COBERTURA MATCH (vendedores) e o bloco dos gerentes (GV) |
| `estoque_dia.csv` | Produtos liberados para venda no dia (exportado do CORA): código, descrição e saldo disponível. Opcional: sem ele a distribuição sai sem % e sem a lista de produtos sem venda |
| `volume_P2.xlsx` | Produtos de cada grupo P2 (coluna `Embal 13`: NAB ZERO, PEPSI P2) |
| `01.20.11.csv` | Fator hecto de cada produto. O CORA manda volume 0 nos pedidos aguardando alocação (ex.: venda de sexta para segunda); com ele o HL é calculado |
| `calendario.xlsx` | **Dias de entrega do mês**, coluna `Data`, informados à mão |
| `tarefas.xlsx` | Opcional. Exportação das tarefas dos PDVs (aceita também o nome `terafas.xlsx`): Data Visita, Pdv, Setor, Categoria, Texto da Tarefa, QTD Solicitada, QTD Já Comprada, Completa |
| `historico_compras.xlsx` | Opcional. Notas de venda dos últimos meses: usado nas tarefas "sem compra há N meses" |
| `grupos_tarefas.xlsx` | Criada pelo `gerar.py`: produtos de cada produto/grupo citado nas tarefas (revise as linhas em amarelo) |
| `SCORE5.xlsx` | Opcional. Base fechada do Score 5: CHAVE PDV, RN, BASE (CORE ou HIGH END), NOME PDV, META TASK. Liga a aba **Score 5** |
| `PlanificPortfolio.xlsx` | Opcional. Exportação do Planificador Portfolio (metas dos dois itens e SKUs já comprados) |
| `usuarios.xlsx` | Opcional. **Login por pessoa**: cada um vê só o que o perfil permite (ver abaixo). Sem ela, vale a senha única do `senha.txt` |

Na primeira execução do mês, se `calendario.xlsx` não existir, o script cria um modelo com segunda a
sexta (sem entrega nem faturamento no sábado desde 19/12/2026). Apague os feriados e os dias sem entrega e rode de
novo. Pedido marcado para um dia fora do calendário conta no próximo dia de entrega: a venda de sexta e qualquer pedido
de sábado entram na segunda. Se um sábado tiver entrega, é só incluir a data na planilha.

## Rotina de atualização

1. Exporte a base de vendas do CORA e salve como `base_vendas.csv` nesta pasta.
2. Se o REAL faturado mudou, atualize a coluna REAL do `metas.xlsx`.
3. Rode:
   ```
   python gerar.py
   ```
   O terminal mostra um resumo (próxima entrega, % de cada KPI e avisos). Confira antes de publicar.
   Os avisos da base (produtos sem cadastro, setores sem meta etc.) ficam no arquivo local `avisos.txt`.
   Esse arquivo não vai para o Git.
4. Publique:
   ```
   git add index.html
   git commit -m "Atualiza painel"
   git push
   ```

## Regras de cálculo

- Entram só itens de **VENDA**. Trocas, bonificações e remessas ficam fora. Pedidos **cancelados** e **rejeitados** também ficam fora.
- Só conta a **próxima data de entrega** da base (a menor). Pedidos agendados para datas seguintes não entram.
- **Projetado = REAL (metas.xlsx) + venda do dia**. % = Projetado ÷ Meta. Falta = Meta − Projetado.
- **Tarefas do dia:** tarefas com Data Visita igual ao dia da base de vendas (sem tarefa nesse dia, o último dia antes dele).
  Cada tarefa é conferida **pelo enunciado**, somando a "QTD Já Comprada" da planilha com os pedidos válidos lançados
  no dia (`data_entrada` da base):
  - "cobertura/venda de N caixa(s) de X", "[VM] 1 cx de X", missões e nomes de produto: caixas de X ≥ meta;
  - "N SKUs distintos de X": SKUs diferentes de X ≥ meta;
  - "venda de N reais de X": R$ de X ≥ meta;
  - "qualquer SKU de X" (Mondelez, Diageo, água...) e "qualquer produto": comprou algo de X no dia;
  - "[PROATIVA] cada SKU de X sem compra há N meses": comprou no dia um SKU de X que o PDV não comprou nos últimos
    N meses (pelo `historico_compras.xlsx`).
  A meta é a "QTD Solicitada" (ou o número do texto). Completa = 1 na planilha também conta como feita.
  Ranking por vendedor (% feitas), quadro por categoria e, clicando no vendedor, cada tarefa de cada cliente com o
  progresso (ex.: "2/7 cx", "R$ 1.392/2.800") e o status.
- **`grupos_tarefas.xlsx`** (criada pelo `gerar.py`): liga cada produto/grupo citado nas tarefas (coluna Alvo) aos
  códigos de produto, com uma sugestão automática (MATCH = produtos Beats). **Linhas em amarelo (PREENCHER)** não têm
  sugestão (ex.: MEGA BRANDS): as tarefas delas ficam "sem regra" e fora da conta até você colocar os códigos. Pode corrigir qualquer
  linha; o script só acrescenta alvos novos e não mexe nas existentes (apague a linha para refazer a sugestão).
- **Aba Score 5**: realizado = cerveja já faturada (`compras_mes.xlsx`, coluna Total: venda 51 + bonificação 52, sem Beats, igual ao planificador) + pedidos lançados que
  ainda não viraram nota. Portfólio ideal exige os **dois** itens do cliente; os SKUs já comprados vêm da
  `PlanificPortfolio.xlsx` e um pedido só soma SKU que ainda não foi comprado. Para o número bater, exporte
  `compras_mes.xlsx` e `PlanificPortfolio.xlsx` **todo dia**: o painel avisa quando faltam dias de nota.
  RN fora da equipe aparece como "Outros" só no Geral. O perfil MKP não vê a aba.
- **`compras_mes.xlsx`** (aceita também `compas_mes.xlsx`; notas do mês, mesmo layout do histórico): o produto que o
  cliente já comprou num pedido anterior do mês **não conta de novo** nas tarefas de caixas, SKUs distintos, qualquer
  SKU e SKU novo (nas de R$ o valor continua somando). A evidência mostra "Não contam (já comprados no mês): ...".
  Atualize o arquivo junto com a base de vendas.
- **Pontos**: a coluna "Pontuação" da planilha de tarefas. O painel mostra os pontos das tarefas feitas no dia (card,
  ranking, detalhe do vendedor, TV e PDF).
- **`evidencias_tarefas_AAAA-MM.xlsx`** (criada pelo `gerar.py`, uma por mês): cada tarefa feita com data, vendedor,
  cliente, pontos, número do pedido e os produtos/quantidades/valores que a validaram. Cada execução refaz só as
  linhas do dia da base; os dias anteriores ficam guardados. A coluna "Situação na planilha" mostra se a tarefa
  já estava Validada, Completa ou **Em aberto (em laranja)**: essas são as que podem precisar de contestação.
  Abas "Resumo por vendedor" e "Pontos por dia". Guarde os arquivos dos meses anteriores (ficam fora do git).
- **`historico_compras.xlsx`**: a primeira leitura demora ~1 min; depois fica guardada em `.historico_cache.pkl`
  até o arquivo mudar.
- **Red Bull** (tipo "NAB e Mkp") conta em NAB (HL) **e** na meta de MKP (R$), mas **não** entra na distribuição MKP nem na venda MKP do dia (na distribuição ele conta no total).
- **Pedidos bloqueados** contam na venda do dia, mas aparecem em "Pedidos em risco".
- **Itens em FALTA** (Situação atend. item) saem da venda do dia e aparecem em "Faltas da próxima entrega".
- **Pontos Force:** mostra só o REAL da planilha, sem somar a venda do dia.
- **Devolução e Contas a receber:** só o REAL da planilha, em %. A meta é um **teto** (quanto menor, melhor): bate quem fica abaixo dele. Mostra folga ou excesso em pontos percentuais e o prêmio (coluna GANHOU?). O total da mesa é a meta do gerente (GV); o geral mostra quantos vendedores ficaram dentro.
- **Cobertura Match:** só o REAL da planilha, em %. Aqui quanto **maior**, melhor: bate quem chega na meta (90%). Mostra quanto falta em pontos percentuais. Total da mesa = linha do GV.
- **Volume HE:** em HL. A venda do dia dos produtos marcados com `HE` na coluna **HE ?** da `base_produtos.xlsx` soma no REAL (e continua contando em Cerveja).
- **Distribuição de SKUs:** produtos diferentes vendidos por vendedor para a próxima entrega (sem cancelados e sem faltas), no total **sem os produtos MKP** (Cerveja, NAB e Red Bull) e só MKP (sem Red Bull), cada um com % sobre os seus liberados no `estoque_dia.csv`. Ranking do maior para o menor; clique no vendedor para ver os produtos que ele vendeu (total e MKP). **Em estoque sem venda:** produtos do estoque com saldo que ninguém do filtro (geral, mesa ou vendedor) vendeu.
- **Venda MKP do dia:** ranking dos setores pelo R$ de MKP vendido para a próxima entrega (sem Red Bull), com quantidade e SKUs, e a lista de produtos MKP vendidos com quantidade, R$ e quantos setores venderam. Clique num vendedor para ver só os produtos dele; ordene por R$ ou por quantidade.
- **Meta em branco** na planilha aparece como "Sem meta".
- **NAB Zero P2 e Pepsi P2:** em HL. A venda do dia dos produtos do `volume_P2.xlsx` soma no REAL. A falta aparece em pacotes (1 pacote = 0,12 HL, arredondado para cima) ou como "✓ bateu".
- **Ritmo esperado** = dias do calendário até a próxima entrega ÷ total de dias do calendário.
  - Verde: % ≥ ritmo.
  - Amarelo: % ≥ 90% do ritmo.
  - Vermelho: % abaixo disso.

## Formas de abrir

- **PC / celular:** o link do GitHub Pages. Clique num vendedor para ver os clientes e num cliente para ver os produtos.
- **Exportar PDF** (botão no topo do painel): relatório de metas por **mesa** (Geral, Mesa A, Mesa B ou todas, uma por página) ou por **vendedor** (um, todos de uma mesa ou todos, um por página).
  - Traz Meta, Real faturado, Venda do dia, Real + dia, %, Falta e Status das 6 metas, a venda da próxima entrega e, no da mesa, a tabela de vendedores.
  - No de vendedor, marque "Incluir clientes da próxima entrega" para listar os clientes e os itens em falta.
  - Abre a janela de impressão do navegador: escolha **Salvar como PDF**.
- **TV da sala de vendas:** são 2 painéis. Escolha pelo link ou pela barra que aparece no canto quando o cursor do controle se mexe (some sozinha depois de 6 segundos).

  | Link (no final do endereço) | O que mostra |
  |---|---|
  | `?tv` | **Resumo** fixo, visão Geral: 6 metas com % total, falta e % de cada mesa |
  | `?tv&mesa=a` / `?tv&mesa=b` | Resumo só da Mesa A / Mesa B (meta e venda do dia de cada KPI) |
  | `?tv&mesa=rodizio` | Resumo alternando Geral → Mesa A → Mesa B a cada 30 s |
  | `?tv=detalhe` | **Detalhe por vendedor** (o painel anterior), em rodízio: Geral, Mesa A e Mesa B, cada uma com metas principais e metas extras, 30 s por tela |
  | `?tv=detalhe&mesa=a` | Detalhe por vendedor só da Mesa A (alterna metas principais e extras) |
  | `?tv=detalhe&mesa=b&tela=principais` | Detalhe da Mesa B **parado** nas metas principais (não troca a cada 30 s) |
  | `?tv=detalhe&mesa=b&tela=extras` | Detalhe da Mesa B **parado** nas metas extras |
  | `?tv=detalhe&tela=teto` | Detalhe **parado** nas metas em % (Devolução, Contas a receber e Cobertura Match) |
  | `?tv=detalhe&tela=sku` | Detalhe **parado** na distribuição de SKUs e produtos sem venda |
  | `?tv=detalhe&tela=tarefas` | Detalhe **parado** nas tarefas do dia |
  | `?tv=detalhe&tela=mkp` | Detalhe **parado** na venda MKP do dia (ranking e produtos) |

  - Na barra de escolha, o painel de detalhe tem também **Tela: Alternar a cada 30 s / Fixa: metas principais / Fixa: metas extras**.
  - A escolha fica no link, então depois de cada recarga (a cada 5 minutos) a TV continua no mesmo painel.
  - A tela é montada em 1920×1080 e se ajusta à TV. As setas e a rolagem do controle remoto não mexem a tela.
  - No Fire Stick, abra o link no **Silk** e ative a tela cheia pelo menu do navegador.
  - Se a TV cortar as bordas, acrescente `&zoom=0.95` (ou 0.9) para deixar uma margem.

O botão **Sair** apaga a senha lembrada no aparelho.

## Publicar no GitHub Pages (uma vez)

1. Crie um repositório no GitHub e faça o push da branch `main`.
2. No repositório, vá em **Settings → Pages → Build and deployment → Source: Deploy from a branch**.
3. Escolha a branch `main` e a pasta `/ (root)`.
4. O endereço aparece em alguns minutos. Depois de cada push, o GitHub Pages leva de 1 a 2 minutos para atualizar.

> Com o GitHub gratuito, o repositório precisa ser **público** para usar o Pages. Isso é seguro aqui:
> só vão para o repositório o código e o `index.html` criptografado, e as bases e a senha ficam no seu PC.

## Trocar a senha

Altere `senha.txt`, rode `python gerar.py` e publique. Os aparelhos que tinham a senha lembrada vão
pedir a nova senha.

## Acesso por usuário (`usuarios.xlsx`)

Com a planilha `usuarios.xlsx` na pasta, a página pede **usuário e senha** e cada login abre só o
seu recorte dos dados. O `senha.txt` deixa de ser usado.

| Login | Senha | Perfil | Acesso | Nome |
|---|---|---|---|---|
| diretoria | (senha) | diretoria | | Diretoria |
| daniel | (senha) | gerente | A | Daniel |
| guilherme | (senha) | vendedor | 101 | Guilherme |
| marketplace | (senha) | mkp | | Equipe MKP |
| tv-sala | (senha) | tv | | TV da sala |

- **diretoria** e **tv**: tudo (as duas mesas, todas as metas). Use o login `tv` no Fire Stick com "Lembrar".
- **gerente**: só a mesa da coluna Acesso (`A` ou `MESA A`), com os vendedores dela.
- **vendedor**: só ele mesmo (código do setor na coluna Acesso), sem colegas nem total da mesa.
- **mkp**: o MKP da revenda toda: meta de faturamento MKP, distribuição MKP, venda MKP do dia e
  produtos MKP em estoque sem venda. Não vê Cerveja, NAB nem as outras metas.

O login não diferencia maiúsculas. O `gerar.py` mostra a lista de usuários e avisa senhas com menos
de 8 caracteres. Para tirar o acesso de alguém, apague a linha, rode o `gerar.py` e publique.

> Segurança: a página fica pública no GitHub, criptografada. Senha fraca pode ser descoberta por
> tentativa, então use senhas longas (10+ caracteres). Quem sair da planilha perde o acesso na
> próxima publicação, mas as versões antigas do `index.html` continuam no histórico do Git.

## Testes

```
python -m pytest
```
