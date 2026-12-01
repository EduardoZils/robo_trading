# Regras do robô — referência completa

Este documento descreve **todas** as regras que o robô segue hoje, conferidas direto no código
(`bot/motor.py`, `bot/estrategia.py`, `bot/indicadores.py`, `bot/mercado.py`, `bot/corretoras.py`,
`bot/exchange.py`, `bot/config.py`, `iniciar_robo.py` e `bot/painel.py`).

Os números entre parênteses são os valores atuais do `config.json`. Se você mudar o arquivo,
a regra continua a mesma, só muda o número. Mudanças no `config.json` só valem depois de religar o robô.
As exceções são a lista de pares, o **ciclo e o risco** (intervalo entre os ciclos, tamanho de cada compra e limite de
perda diária), as **regras de compra** (filtro de tendência, filtro de mercado, horário da bolsa e máximo de posições abertas)
e a **estratégia** (tamanho das velas, RSI máximo, velas de confirmação, stop-loss, take-profit e proteção de ganho), que você
troca no painel, em **Configurações**, sem religar. Depois de salvas no painel, elas têm prioridade sobre o `config.json`.
O **modo de operação** (papel, demo ou produção) e as **chaves de API** também são trocados no painel
(Configurações → Geral), mas o modo só passa a valer depois de religar o robô e o painel.
Os números deste documento são os da **regra original**; os valores em uso agora aparecem no painel e no log
(linhas "Regras:" e "Estratégia:").

---

## 1. Visão geral do ciclo

A cada **15 segundos** (`verificar_a_cada_segundos`), o robô faz um ciclo, sempre nesta ordem:

1. **Lê o preço atual** de cada par da lista e também dos pares removidos que ainda têm posição aberta.
   Todos os preços vêm numa única consulta à Binance. Se ela falhar, o robô pergunta par a par.
2. **Calcula o patrimônio**: USDT disponível + quantidade de cada ativo × preço atual.
3. **Confere o limite de perda diária** (seção 5).
4. **Para cada par, na ordem da lista do painel:**
   1. se houver posição aberta, confere o **stop-loss** e o **take-profit** (seção 3). Isso acontece em todo ciclo;
   2. se uma **vela de 15 minutos acabou de fechar**, busca a vela nova na Binance e roda a **estratégia**
      (seção 2). Isso acontece só uma vez por vela. Entre uma vela e outra, o robô nem consulta as velas.
5. **Registra** o patrimônio (gráfico do painel), os preços, o saldo e a decisão de cada par.

O intervalo mínimo entre ciclos é de 5 segundos, mesmo que um ciclo demore.

---

## 2. Estratégia (decide COMPRAR, VENDER ou AGUARDAR)

### Quando roda
- Só com **velas fechadas** de **15 minutos** (`intervalo_vela`). A vela que ainda está em formação é ignorada.
- Cada vela é analisada **uma única vez**. O robô guarda no banco qual foi a última vela analisada de
  cada par, então religar o robô não repete a análise da mesma vela.
- Na prática, a análise acontece até 15 segundos depois de 00, 15, 30 e 45 minutos de cada hora.
- Precisa de pelo menos 23 velas fechadas (média lenta + 2). Com menos que isso, a decisão é
  "AGUARDAR — histórico insuficiente".

### Histórico de velas
- Na **primeira análise de cada par**, o robô baixa as **últimas 1000 velas** (o máximo que a Binance entrega
  de uma vez; são cerca de **10 dias** em velas de 15 minutos). Na prática ficam 999 fechadas, porque a última
  ainda está em formação.
- Isso acontece **ao ligar o robô** (para todos os pares) e **ao adicionar um par novo** no painel. Por isso um
  par novo já pode ser analisado na primeira vela que fechar, sem esperar dias juntando histórico.
- Depois disso, a cada vela nova o robô busca só as **5 velas mais recentes** e junta ao histórico guardado na
  memória, mantendo sempre as 1000 mais novas.
- Se faltar alguma vela no meio (por exemplo, a internet caiu por uma hora), o robô baixa o histórico inteiro
  de novo. Por garantia, ele também baixa tudo de novo a cada **6 horas**.
- Um par removido da lista perde o histórico guardado. Se ele voltar, o histórico é baixado de novo, completo.
- O histórico fica só na memória. Ao religar, é baixado de novo.
- **Para conferir:** no painel, clique em um ativo do quadro **Carteira**. Abre o gráfico de velas desse par com as
  mesmas 1000 velas e as mesmas médias (9, 21 e 200) que o robô usa, as setas das compras e vendas feitas, e, se
  houver posição aberta, as linhas do preço de compra, do stop-loss e do take-profit. Nas ações tokenizadas, uma
  faixa marca o horário do pregão americano.

### Indicadores
- **Média rápida**: média móvel **exponencial** dos preços de fechamento das últimas **9** velas
  (`media_rapida`), cerca de 2h15. "Exponencial" quer dizer que as velas mais recentes pesam mais.
- **Média lenta**: média móvel exponencial das últimas **21** velas (`media_lenta`), cerca de 5h15.
- **RSI**: índice de força relativa no método de Wilder, com **14** velas (`rsi_periodo`).
  Vai de 0 a 100: acima de 70 indica que o preço subiu rápido demais.
- **Média longa (filtro de tendência)**: média móvel exponencial das últimas **200** velas (`media_tendencia`),
  cerca de 2 dias. Só é calculada com o filtro de tendência ligado. Com menos de 200 velas no histórico,
  ela não existe e o filtro bloqueia a compra.

### Regras de decisão
O robô compara a diferença entre as médias (rápida − lenta) na **penúltima** e na **última** vela fechada:

| Situação | Decisão |
|---|---|
| A rápida estava **abaixo ou igual** à lenta e passou para **acima** (cruzamento de alta), o preço de fechamento está **acima da média de 200** (só com o filtro de tendência ligado) e o RSI está **abaixo de 70** (`rsi_maximo_para_comprar`) | **COMPRAR** |
| Cruzamento de alta, mas o preço está **igual ou abaixo da média de 200** (filtro de tendência ligado) | **AGUARDAR** (tendência de fundo de baixa) |
| Cruzamento de alta com o filtro ligado, mas ainda **sem 200 velas** de histórico | **AGUARDAR** |
| Cruzamento de alta, mas RSI **igual ou acima de 70** | **AGUARDAR** (preço esticado demais) |
| A rápida estava **acima ou igual** à lenta e passou para **abaixo** (cruzamento de baixa) | **VENDER** |
| Qualquer outro caso (não houve cruzamento nesta vela) | **AGUARDAR** |

Consequências importantes:
- **Não compra no meio de uma alta.** Se o cruzamento aconteceu antes, o robô espera o próximo.
- **Se o RSI ou o filtro de tendência bloquear a compra, ela não acontece depois** na mesma alta, mesmo que o
  preço passe para cima da média de 200 em seguida. É preciso um novo cruzamento.
- O **RSI e o filtro de tendência não influenciam a venda**. O cruzamento de baixa vende sempre.
- **Cruzamentos perdidos não voltam.** Se o robô estava desligado ou sem conexão quando o cruzamento
  aconteceu, ao voltar ele só olha a última vela fechada e não compra.

### Filtros aplicados a um sinal de COMPRAR
Mesmo com sinal de compra, o robô **não compra** se:
1. o par foi **removido da lista** no painel (modo "só venda");
2. **já existe posição** aberta nesse par (nunca compra duas vezes o mesmo par nem faz preço médio);
3. o par é uma **ação tokenizada**, a opção de horário da bolsa está ligada e o pregão americano não está
   aberto (veja abaixo);
4. o **limite de perda diária** foi atingido (seção 5);
5. o **filtro de mercado** está ligado e diz que o mercado de cripto está em queda (veja abaixo);
6. já existem **5 posições abertas** (`maximo_posicoes_abertas`, de 1 a 10, editável no painel). Como os pares
   são avaliados na ordem da lista do painel, quem vem primeiro na lista tem prioridade. Cada compra usa 10% do
   USDT livre naquele momento, então com 5 posições ficam aplicados no máximo uns 41% do dinheiro;
7. o valor da compra fica **abaixo do mínimo** (seção 4).

### Filtro de mercado (opcional, desligado na regra original)
Olha o mercado de cripto **como um todo**, não cada moeda. Em queda geral quase todas as moedas caem juntas
e os sinais de compra viram prejuízo; com o filtro ligado, o robô **não abre compras novas** enquanto o
mercado estiver em queda. Escolhido no painel (Configurações → Regras de compra):
- **Desligado** (padrão do `config.json`).
- **BTC acima da média de 200 velas de 4 horas** (cerca de 33 dias): compra liberada só com o último
  fechamento de 4 horas do BTC acima dessa média.
- **Mais da metade dos pares acima da média de 50 dias**: conta quantos pares de cripto da lista têm o
  último fechamento diário acima da própria média de 50 dias. Pares com menos de 50 dias de histórico ficam
  de fora da conta.

Detalhes:
- Médias exponenciais, com velas fechadas da Binance. O robô confere o mercado **a cada 15 minutos** e o
  resultado aparece no painel e no log (linha "Filtro de mercado").
- **Vendas não são afetadas**: stop-loss, take-profit, proteção de ganho e cruzamento de baixa seguem normais.
- **Ações tokenizadas não são afetadas** (seguem a bolsa americana, não o mercado de cripto).
- Se o robô não conseguir consultar o mercado, usa a última resposta; se ainda não tiver nenhuma, **não compra**
  por segurança e tenta de novo em 1 minuto.
- Na simulação com os 90 dias até 24/11/2026, o filtro do BTC reduziu a perda da regra original de −66,56
  para −21,57 USDT e levou a combinação 1h + RSI 60 de +27,97 para +41,20, principalmente por ficar de fora
  da queda de novembro. O custo esperado é entrar atrasado quando o mercado volta a subir.
- Ligado no robô principal em 24/11/2026 com "BTC acima da média de 200 velas de 4 horas". As carteiras da
  comparação ficam **sem** o filtro, para mostrar o que teria acontecido sem ele.

### Ações tokenizadas e horário da bolsa americana
- **O que é ação tokenizada:** pares como TSLABUSDT e NVDABUSDT, que acompanham ações americanas e negociam
  24 horas na Binance. O robô reconhece esses pares por uma marca que a Binance coloca só neles (um grupo de
  permissão próprio, conferido nas 112 ações listadas em novembro/2026, na Binance real e na Demo). No painel,
  eles aparecem com a etiqueta **AÇÃO**.
- **A regra** (`acoes_somente_no_horario_da_bolsa`, ligada): o robô só **compra** uma ação tokenizada quando
  **as duas coisas** valem:
  1. a bolsa americana está aberta **agora**;
  2. a vela que deu o sinal se formou **inteira** dentro do pregão.
- **Pregão:** segunda a sexta, das **9h30 às 16h00 de Nova York**. Em Brasília isso dá **11h30 às 18h00**
  quando os EUA estão no horário de inverno (novembro a março) e **10h30 às 17h00** no horário de verão
  (março a novembro). O robô calcula a troca de horário dos EUA sozinho.
- **Feriados da bolsa** (sem pregão): Ano-Novo, Martin Luther King, Presidents' Day, Sexta-feira Santa,
  Memorial Day, Juneteenth, 4 de Julho, Labor Day, Ação de Graças e Natal. Quando o feriado cai no sábado,
  a folga é na sexta; no domingo, na segunda. A exceção é o Ano-Novo no sábado, que não tem folga.
- **Não considera os dias de pregão reduzido** (fechamento às 13h00 na véspera de Natal e no dia seguinte
  à Ação de Graças). Nesses dias o robô acha que a bolsa vai até 16h00.
- Na prática: a primeira compra possível do dia vem da vela das 9h30–9h45 de Nova York, analisada logo depois
  das 9h45. A última vem da vela das 15h30–15h45, analisada logo depois das 15h45. A vela das 15h45–16h00
  fecha com a bolsa já fechada e não gera compra. Uma compra perto do fechamento pode ficar aberta durante a
  noite.
- **O que continua funcionando fora do pregão:** stop-loss, take-profit e a venda por cruzamento de baixa.
  A regra só bloqueia compras.
- Criptomoedas (BTC, ETH etc.) não são afetadas: compram a qualquer hora.

### Sinal de VENDER
- Com posição aberta: **vende a posição inteira**, com lucro ou com prejuízo.
- Sem posição aberta: nada acontece. Não existe venda a descoberto.

---

## 3. Stop-loss, take-profit e proteção de ganho

São as **únicas** regras de saída além do cruzamento de baixa. Os três são editáveis no painel e valem na hora,
inclusive para as posições que já estão abertas.

| Regra | Valor | Quando dispara |
|---|---|---|
| **Stop-loss** | **2%** (`stop_loss_percentual`) | preço atual **≤** preço de compra − 2% |
| **Take-profit** | **4%** (`take_profit_percentual`) | preço atual **≥** preço de compra + 4% |

Detalhes:
- São conferidos **em todo ciclo (15 s)**, sem esperar a vela fechar. Eles vêm **antes** da estratégia:
  se um deles vender, a estratégia daquele par não roda nesse ciclo.
- A referência é o **preço de mercado no momento da compra** (`preco_entrada`), e a variação é calculada
  só sobre o preço, **sem descontar as taxas**.
- Por causa das taxas (0,1% na compra + 0,1% na venda), o resultado em USDT fica um pouco diferente:
  - take-profit de +4% no preço → **cerca de +3,8%** no bolso;
  - stop-loss de −2% no preço → **cerca de −2,2%** no bolso.
- Exemplo: compra a 100,00 → stop-loss em 98,00 ou menos, take-profit em 104,00 ou mais.
- A venda é **a mercado**, pelo preço do momento. Se o preço despencar entre duas conferências
  (15 s), a venda pode sair **pior** que −2%. Não há garantia de preço.
- No modo papel, o preço da venda é lido de novo na hora de vender, então pode diferir um pouco
  do preço que disparou a regra.
- **Funcionam só com o robô ligado.** Não existe ordem registrada na Binance (OCO). Se o robô
  ou o computador parar, ninguém vigia a posição até ele voltar.
- Também valem para pares removidos da lista que ainda têm posição ("só venda").

### Proteção de ganho (opcional, desligada na regra original)
- Ligada no painel, com dois números: a **alta que liga a proteção** (ex.: 1,5%) e o **ponto de venda** (ex.: +0,2%).
- O robô guarda o preço mais alto desde a compra. Se ele chegou a +1,5% ou mais e o preço volta para +0,2% ou
  menos, vende. Serve para uma operação que já estava no lucro não terminar no prejuízo.
- É conferida em todo ciclo, depois do stop-loss e antes do take-profit. O ponto de venda precisa ser menor
  que a alta que liga a proteção, e a proteção precisa ligar antes do take-profit.

### O que NÃO existe hoje
Para não haver dúvida: o robô **não tem**
- stop móvel (trailing stop), que sobe junto com o preço (a proteção de ganho é só um piso fixo);
- venda parcial (realizar só parte do lucro);
- saída por tempo (vender após X horas);
- ordem de stop registrada na Binance (OCO);
- venda a descoberto, alavancagem ou contratos futuros;
- compra adicional para fazer preço médio.

---

## 4. Tamanho de cada compra

- Cada compra usa **10% do USDT disponível** (`percentual_do_saldo_por_operacao`), não do patrimônio total.
  Exemplo: com 1.000 USDT livres, a primeira compra é de 100. Com 900 livres, a segunda é de 90.
- **Valor mínimo** da compra: o maior entre **10 USDT** (`valor_minimo_ordem_usdt`) e o mínimo exigido
  pela Binance para o par. Abaixo disso, a compra é ignorada e o log avisa.
- O `config.json` só aceita esse percentual entre 0 e 50. Acima disso, o robô não liga.
- **Sempre vende a posição inteira.** Não há venda parcial.

---

## 5. Limite de perda diária

- Se o **prejuízo realizado no dia** chegar a **5%** (`perda_maxima_diaria_percentual`) do patrimônio
  do início do dia, o robô **para de comprar** até o dia seguinte.
- **O que continua funcionando:** stop-loss, take-profit e vendas por cruzamento de baixa. A pausa
  só bloqueia compras.
- **"Dia" é o dia em UTC**: vira às **21:00 no horário de Brasília**.
- O **patrimônio do início do dia** é o valor medido no **primeiro ciclo** do dia UTC. Se o robô estiver
  desligado às 21:00, vale o valor medido quando ele ligar.
- **Só conta prejuízo realizado**, ou seja, de operações já vendidas, somando os lucros e prejuízos do dia.
  Uma posição aberta no vermelho não conta até ser vendida.
- Exemplo: patrimônio de 1.000 no início do dia → limite de −50 USDT em vendas no dia.
- O painel mostra "compras pausadas pelo limite diário" quando isso acontece.

---

## 6. Como as operações são executadas

### Modo papel (atual: `"modo": "papel"`)
- Nenhuma ordem sai do seu computador. O robô **simula** as compras e vendas com preços reais.
- Saldo inicial simulado: **1.000 USDT** (`saldo_inicial_usdt`). Ele só é usado na primeira vez; depois
  o saldo fica guardado no banco de dados.
- Taxa simulada: **0,1%** por ordem (`taxa_percentual`):
  - na **compra**, a taxa sai da quantidade recebida (paga 100 USDT, recebe 99,9 USDT em ativo);
  - na **venda**, a taxa sai do valor recebido em USDT.
- A quantidade comprada é arredondada **para baixo** no passo mínimo do par na Binance.
- Fonte de preços: **Binance produção** (`fonte_precos_no_modo_papel: "producao"`), somente leitura,
  sem chaves e sem ordens. Com `"demo"`, lê os preços da Binance Demo.
- Banco de dados: `dados/robo_papel.db`.

### Modo demo (`"modo": "demo"`)
- Envia **ordens a mercado** de verdade para a conta **Demo** da Binance (dinheiro fictício).
- Precisa das chaves no arquivo `chaves.env`. Sem elas, o robô não liga.
- Compra pelo valor em USDT, arredondado para baixo em 2 casas decimais.
- A taxa cobrada no próprio ativo é descontada da quantidade registrada.
- Na venda, vende o menor valor entre a quantidade registrada e o saldo livre do ativo na conta.
- Banco de dados separado: `dados/robo_demo.db`. Os históricos dos modos não se misturam.

### Modo produção (`"modo": "producao"`): DINHEIRO DE VERDADE
- Envia ordens a mercado para a sua **conta real** da Binance (`https://api.binance.com`), com o seu dinheiro.
  Funciona igual ao modo demo (mesmas regras de compra, venda e risco), só que com dinheiro real.
- Usa chaves próprias (`BINANCE_PROD_API_KEY` e `BINANCE_PROD_API_SECRET` no `chaves.env`), separadas das
  chaves da Demo. Sem elas, o robô não liga.
- **Para ligar pelo painel:** cadastrar as chaves da conta real e digitar a frase **OPERAR COM DINHEIRO REAL**.
  Depois é preciso fechar e abrir de novo o robô e o painel.
- **Conferência da chave ao ligar:** o robô consulta na Binance as permissões da chave
  (`/sapi/v1/account/apiRestrictions`) e **se recusa a ligar** se ela puder sacar, fazer transferência interna
  ou transferência universal, ou se não puder negociar Spot. Se a consulta falhar, o robô também não liga.
- O tamanho de cada compra é calculado sobre o **USDT livre da conta real inteira**. Se a conta tiver mais
  dinheiro do que você quer arriscar, deixe no Spot só o valor que o robô pode usar.
- O log começa com um aviso destacado de que o modo é produção, e o painel mostra **PRODUÇÃO · DINHEIRO REAL**.
- Banco de dados separado: `dados/robo_producao.db`.

### Como o resultado é calculado
- **Resultado de uma operação** = USDT recebido na venda (já sem a taxa) − USDT pago na compra.
  Já inclui as duas taxas.
- **Patrimônio** = USDT disponível + cada posição × preço atual. Ele não desconta a taxa da venda futura.
- **Acerto** no painel = porcentagem das operações fechadas com resultado positivo.

---

## 7. Pares analisados

- A lista de pares é escolhida no painel, em **Configurações**. Ela fica guardada no banco de dados
  e **tem prioridade sobre a lista do `config.json`**, que só vale na primeira vez.
- No máximo **20 pares** e no mínimo **1**. Só aceita pares que existem na Binance, cotados em USDT.
- A troca vale **no próximo ciclo**, em até 15 s, sem religar.
- **Remover um par com posição aberta** deixa ele em modo **"só venda"**: o robô continua aplicando o
  stop-loss, o take-profit e a venda por cruzamento até a posição ser vendida, mas não compra mais nele.
- Ao ligar, pares que não existem na fonte de preços são **retirados da lista** com um aviso no log.

---

## 8. Travas de segurança

- **Endereço da Demo travado:** o `url_api` precisa ser `https://demo-api.binance.com`. Com qualquer outro
  endereço, o robô se recusa a ligar. O modo produção não usa esse campo: fala sempre com `https://api.binance.com`.
- **Conta real só no modo produção:** nos modos papel e demo, a conexão com a Binance real nunca recebe chaves,
  e o código bloqueia qualquer consulta de conta ou envio de ordem por ela.
- **Modo produção com confirmação e chave conferida:** só liga pelo painel com as chaves da conta real e a frase
  de confirmação, e o robô não opera se a chave puder sacar ou transferir (veja a seção 6).
- **Chaves:** use só as permissões de leitura e negociação Spot, nunca saque nem transferências. Elas ficam só no
  `chaves.env` (fora do GitHub); o painel nunca mostra a chave secreta e da API Key mostra só os 4 últimos caracteres.
- **Painel só no seu computador:** ele responde apenas em `127.0.0.1` (localhost) e só aceita pedidos endereçados
  a `127.0.0.1` ou `localhost` na porta dele. Mudanças de pares, regras, modo e chaves exigem também um cabeçalho
  que só o próprio painel envia, então outros sites não conseguem alterá-las.
- **Regras salvas pelo painel são conferidas:** a média de tendência precisa ter entre 50 e 500 velas e ser
  mais longa que a média lenta; velas de 15 min, 30 min, 1 h ou 4 h; RSI máximo de 30 a 100; confirmação de
  0 a 3 velas; stop-loss de 0,5% a 20%; take-profit de 0,5% a 50%; proteção de ganho até 20% (ponto de venda
  até 10%, menor que a alta que liga a proteção); intervalo entre ciclos de 5 a 300 segundos; tamanho de cada
  compra de 0,5% a 50%; limite de perda diária de 0,5% a 50%. Valores fora disso são recusados com uma mensagem.
- **Validações do `config.json`:** `modo` precisa ser `papel`, `demo` ou `producao`; `fonte_precos_no_modo_papel`
  precisa ser `producao` ou `demo`; o percentual por operação fica entre 0,5 e 50; o stop-loss precisa
  ser maior que zero. O take-profit não tem validação.

---

## 9. Falhas de conexão e erros

- **Preço de um par falhou:** esse par é pulado no ciclo, sem stop nem estratégia, e os outros seguem.
- **Todos os preços falharam:** o ciclo inteiro é pulado. A cada **10 ciclos seguidos** com falha,
  o log avisa que as posições estão sem vigilância. Quando a conexão volta, ele avisa também.
- **Erro 5xx da Binance (ex.: 502) em consultas:** tenta de novo até 3 vezes, com espera curta.
- **Limite de requisições (429/418):** espera o tempo pedido pela Binance antes de tentar de novo.
- **Erro ao enviar uma ordem (modos demo e produção):** a ordem **não é reenviada**, porque não dá para saber se
  ela foi executada. Reenviar poderia comprar duas vezes.
- **Binance fora do ar ao ligar:** o robô espera e tenta de novo a cada 60 s, em vez de fechar.
- **Erro inesperado num par:** fica registrado no log e o robô segue com os outros pares.
- **Erro inesperado no ciclo:** fica registrado no log e o robô tenta de novo no ciclo seguinte.

---

## 10. Ligar e parar

- **Parar:** `Ctrl+C` na janela do robô, ou criar um arquivo chamado `PARAR` (sem extensão) na pasta
  do projeto. Apague o arquivo para poder ligar de novo.
- **Ao parar, as posições continuam abertas.** Ao religar, o robô as reconhece e volta a cuidar delas.
- Enquanto o robô está desligado, **nada é vigiado**: nem stop-loss, nem take-profit, nem a estratégia.
- Suspensão ou hibernação do computador congela o robô. Bloquear a tela (Win+L) não atrapalha.

---

## 10b. Comparação de estratégias (ao vivo, só no papel)

Um programa separado (`COMPARAR_ESTRATEGIAS.bat`) roda **5 carteiras simuladas lado a lado**, cada uma
começando com 1000 USDT no mesmo momento. Todas usam os mesmos preços reais, a mesma lista de pares e as
mesmas regras gerais salvas no painel (filtro de tendência, horário da bolsa e máximo de posições). A
**estratégia** de cada carteira é sempre a dela: mudar a estratégia do robô principal no painel não mexe nelas.
O **filtro de mercado** também não é copiado: as carteiras ficam sem ele.

| Carteira | O que muda em relação à regra original |
|---|---|
| Regra original | nada: é a referência (velas de 15 min, RSI 70, stop 2%, take 4%) |
| 1h + RSI 60 + stop 4% / take 8% | velas de 1 hora, RSI máximo 60, stop-loss de 4% e take-profit de 8% (entrou em 21/11/2026) |
| Proteção de ganho | depois de subir 1,5%, vende se o preço voltar para +0,2% |
| Velas de 1 hora | as mesmas regras, com velas de 1 hora (a média de 200 velas passa a cobrir uns 8 dias) |
| RSI máximo 60 | não compra com RSI em 60 ou mais (em vez de 70) |

- Até 21/11/2026 havia a carteira **"Confirmação de 2 velas"** no lugar da combinação 1h + RSI 60. Ela saiu
  porque foi a pior na conta com os 90 dias anteriores (o histórico dela fica em `dados/comparacao/confirmacao.db`).
  Continua disponível como estratégia pronta no painel.
- **Estratégias prontas:** no painel, em Configurações → Estratégia, dá para escolher qualquer uma dessas
  estratégias (e a Confirmação de 2 velas) para o robô principal. Os campos são preenchidos e é só salvar.

- Ela **não mexe no robô principal**: tem saldo, posições e operações próprios, em `dados/comparacao/`.
- Nunca envia ordens: usa só os preços públicos da Binance, sem chaves.
- O resultado aparece no painel, no cartão **"Comparação de estratégias"**, com uma tabela e um gráfico.
- O log fica em `dados/comparacao/comparacao.log`, com o nome da carteira em cada linha.
- **Parar:** crie um arquivo `PARAR_COMPARACAO` na pasta do projeto (o `PARAR` do robô principal não para a comparação).
  Ao religar, cada carteira continua de onde parou.
- Com poucas operações, a diferença entre as carteiras ainda pode ser sorte. O ideal é deixar rodar alguns dias.

---

## 11. Resumo dos parâmetros (`config.json`)

| Parâmetro | Valor atual | O que controla |
|---|---|---|
| `modo` | `papel` | papel = simula; demo = ordens na conta Demo; producao = ordens na conta real (troca no painel, vale ao religar) |
| `fonte_precos_no_modo_papel` | `producao` | de onde vêm os preços no modo papel |
| `pares` | BTCUSDT, NVDABUSDT | lista inicial (depois vale a lista do painel) |
| `intervalo_vela` | `15m` | tamanho de cada vela da estratégia (editável no painel) |
| `verificar_a_cada_segundos` | 15 | frequência do ciclo (stop, take-profit, preços) (editável no painel) |
| `estrategia.media_rapida` | 9 | velas da média rápida |
| `estrategia.media_lenta` | 21 | velas da média lenta |
| `estrategia.rsi_periodo` | 14 | velas do RSI |
| `estrategia.rsi_maximo_para_comprar` | 70 | RSI a partir do qual a compra é bloqueada (editável no painel) |
| `estrategia.velas_confirmacao` | 0 (não existe no arquivo) | velas que a alta precisa durar antes de comprar (editável no painel) |
| `estrategia.filtro_tendencia` | ligado | só compra com o preço acima da média longa (editável no painel) |
| `estrategia.filtro_mercado` | `desligado` (não existe no arquivo) | `desligado`, `btc_4h_200` ou `maioria_50d` (editável no painel) |
| `estrategia.media_tendencia` | 200 | velas da média longa do filtro de tendência (editável no painel) |
| `estrategia.acoes_somente_no_horario_da_bolsa` | ligado | ações tokenizadas só compram no pregão americano (editável no painel) |
| `risco.percentual_do_saldo_por_operacao` | 10 | % do USDT disponível em cada compra (editável no painel) |
| `risco.maximo_posicoes_abertas` | 5 | posições abertas ao mesmo tempo, de 1 a 10 (editável no painel) |
| `risco.stop_loss_percentual` | 2,0 | queda do preço que força a venda (editável no painel) |
| `risco.take_profit_percentual` | 4,0 | alta do preço que força a venda (editável no painel) |
| `risco.protecao_ganho_percentual` | 0 = desligada (não existe no arquivo) | alta que liga a proteção de ganho (editável no painel) |
| `risco.protecao_ganho_piso_percentual` | 0,2 (não existe no arquivo) | ponto de venda da proteção de ganho (editável no painel) |
| `risco.perda_maxima_diaria_percentual` | 5,0 | prejuízo do dia que pausa as compras (editável no painel) |
| `risco.valor_minimo_ordem_usdt` | 10 | valor mínimo de uma compra |
| `papel.saldo_inicial_usdt` | 1000 | saldo simulado inicial |
| `papel.taxa_percentual` | 0,1 | taxa simulada por ordem |
| `painel.porta` | 8050 | endereço do painel (http://localhost:8050) |
