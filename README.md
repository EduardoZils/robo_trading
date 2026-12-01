# Robô de trading — Binance Demo

[![Conferência de segurança](https://github.com/EduardoZils/robo_trading/actions/workflows/seguranca.yml/badge.svg)](https://github.com/EduardoZils/robo_trading/actions/workflows/seguranca.yml)

Robô em Python que **compra e vende criptomoedas sozinho**, seguindo regras claras, em **modo papel**
(simulação no seu próprio computador), na conta **Demo** da Binance (dinheiro fictício) ou, se você ligar
conscientemente o **modo produção**, na sua conta real. Vem com um **painel
no navegador** para acompanhar tudo e mudar as regras sem programar, e com uma **comparação ao vivo** de
várias estratégias lado a lado.

- **Não precisa instalar bibliotecas:** só o Python 3.10 ou mais novo.
- **Conta real só com confirmação:** o modo produção exige chaves próprias, uma frase de confirmação no painel
  e uma chave **sem permissão de saque**; sem isso, o robô não liga.
- **Feito para estudar:** tudo é explicado em português simples, no painel, no log e no [REGRAS.md](REGRAS.md).

> [!WARNING]
> Isto é uma ferramenta de estudo, **não uma recomendação de investimento**. Resultados na conta Demo ou
> no papel não garantem resultados com dinheiro de verdade.

## Índice

- [O que ele faz](#o-que-ele-faz)
- [Como o robô decide](#como-o-robô-decide)
- [Segurança](#segurança)
- [Instalação](#instalação)
- [Primeiros passos](#primeiros-passos)
- [O painel](#o-painel)
- [Comparação de estratégias](#comparação-de-estratégias)
- [Configurações](#configurações)
- [Ligar, parar e religar](#ligar-parar-e-religar)
- [Onde ficam os dados](#onde-ficam-os-dados)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Problemas comuns](#problemas-comuns)
- [Contribuir](#contribuir)

## O que ele faz

| Recurso | Em poucas palavras |
|---|---|
| **Estratégia de médias** | Compra quando a média rápida (9 velas) cruza para cima da lenta (21 velas) e vende quando cruza para baixo. |
| **Filtros de compra** | RSI (não compra preço "esticado demais"), filtro de tendência (só compra acima da média de 200 velas) e filtro de mercado (pausa as compras quando o mercado de cripto inteiro está em queda). |
| **Proteções** | Stop-loss, take-profit e proteção de ganho opcional, conferidos a cada 15 segundos, sem esperar a vela fechar. |
| **Limites de risco** | Cada compra usa só 10% do dinheiro livre, no máximo 5 posições ao mesmo tempo e pausa nas compras se perder 5% no dia. |
| **Ações tokenizadas** | Pares como `NVDABUSDT` e `TSLABUSDT` só compram no horário da bolsa americana (com feriados e horário de verão). |
| **Painel no navegador** | Carteira, gráfico de velas com as operações, evolução do patrimônio, última decisão de cada par e todas as configurações. |
| **Comparação ao vivo** | Cinco carteiras simuladas rodando ao mesmo tempo, cada uma com uma variação da estratégia, para ver qual se sai melhor. |
| **Três modos** | **Papel** (simula as ordens no seu computador, sem chaves), **Demo** (ordens na conta Demo da Binance, dinheiro fictício) e **Produção** (ordens na sua conta real, dinheiro de verdade). |

## Como o robô decide

A cada 15 segundos o robô roda um ciclo. As **saídas de proteção** são conferidas sempre; a **estratégia**
só decide quando uma vela de 15 minutos fecha.

```mermaid
flowchart TD
    A[Lê o preço de cada par] --> B{Tem posição aberta?}
    B -- sim --> C{Stop-loss, proteção de ganho<br>ou take-profit?}
    C -- sim --> V[VENDE]
    C -- não --> D
    B -- não --> D{Fechou uma vela nova?}
    D -- não --> F[Espera o próximo ciclo]
    D -- sim --> E{Sinal da estratégia}
    E -- média rápida cruzou para baixo --> V
    E -- média rápida cruzou para cima --> G{Filtros de compra}
    G -- RSI abaixo de 70, acima da média de 200,<br>mercado liberado, limites ok --> K[COMPRA com 10% do saldo livre]
    G -- algum filtro bloqueou --> F
    E -- nenhum cruzamento --> F
```

**Regra original** (os valores do `config.json`):

- **Compra** quando a média rápida (9) cruza para cima da lenta (21), o preço está acima da média de
  200 velas (filtro de tendência) e o RSI está abaixo de 70.
- **Vende** quando a média rápida cruza para baixo da lenta, quando o preço cai 2% desde a compra
  (stop-loss) ou quando sobe 4% (take-profit).
- Taxa simulada de **0,1%** em cada compra e em cada venda; o resultado de cada operação já vem sem as taxas.

Todos esses números podem ser trocados no painel. A descrição completa de cada regra, com exemplos e
casos especiais, está no **[REGRAS.md](REGRAS.md)**.

## Segurança

O robô foi feito para ser seguro mesmo nas mãos de quem está começando:

- **Conta real só no modo produção:** nos modos papel e demo, a Binance real é usada só para ler preços,
  sem chaves, e o código bloqueia qualquer consulta de conta ou envio de ordem por ela.
- **Modo produção protegido:** só liga pelo painel, com as chaves da conta real cadastradas e a frase
  **OPERAR COM DINHEIRO REAL** digitada. Ao ligar, o robô consulta as permissões da chave na Binance e
  **se recusa a operar** se ela puder sacar ou transferir dinheiro.
- **Chaves fora do repositório:** as chaves ficam no arquivo `chaves.env`, que o `.gitignore` impede de ir
  para o GitHub. O painel nunca mostra a chave secreta de volta. Crie as chaves só com **leitura** e
  **negociação Spot**: nunca com saque ou transferências.
- **Painel só no seu computador:** ele responde apenas em `127.0.0.1` e recusa pedidos de outros sites.
- **Valores conferidos:** regras salvas no painel fora dos limites permitidos são recusadas com uma
  mensagem explicando o motivo.

## Instalação

1. **Instale o Python 3.10 ou mais novo** em https://www.python.org/downloads/. No Windows, marque
   **"Add Python to PATH"** na instalação.
2. **Baixe o projeto**, de um destes jeitos:
   - com Git: `git clone https://github.com/EduardoZils/robo_trading.git`
   - sem Git: no GitHub, clique em **Code → Download ZIP** e descompacte a pasta.
3. Pronto: não há nada para instalar com `pip`.

## Primeiros passos

### 1. Rode os testes (opcional, sem internet)

Na pasta do projeto, abra o terminal e rode:

```
python -m testes.teste_offline
```

Todas as linhas devem mostrar `OK`. Leva menos de um minuto.

### 2. Ligue o robô no modo papel

O `config.json` já vem com `"modo": "papel"`: o robô usa preços reais, mas simula as ordens no seu
computador com **1.000 USDT fictícios**. É o jeito mais seguro de começar e não precisa de conta na Binance.

- **Windows:** dê dois cliques em **`INICIAR_ROBO.bat`**.
- **Qualquer sistema:** `python iniciar_robo.py`

### 3. Abra o painel

- **Windows:** dê dois cliques em **`ABRIR_PAINEL.bat`** (o navegador abre sozinho).
- **Qualquer sistema:** `python abrir_painel.py` e acesse http://localhost:8050

O robô e o painel são programas separados: deixe os dois abertos. Se algo der errado, a janela fica
aberta mostrando o erro.

### 4. (Opcional) Ligue a comparação de estratégias

- **Windows:** dê dois cliques em **`COMPARAR_ESTRATEGIAS.bat`**.
- **Qualquer sistema:** `python iniciar_comparacao.py`

O resultado aparece no painel, no quadro **Comparação de estratégias**.

### 5. (Opcional) Passe para o modo Demo

No modo Demo o robô envia ordens de verdade para a conta **Demo** da Binance (dinheiro fictício):

1. Entre em https://demo.binance.com com sua conta Binance.
2. Clique no ícone do perfil → **Demo Trading API** → crie uma chave. Deixe ativas apenas **leitura**
   e **negociação Spot**. Nunca ative saque.
3. No painel, abra **Configurações → Geral → Chaves de API**, cole a API Key e a Secret Key da **Conta Demo**,
   clique em **Salvar chaves** e depois em **Testar**.
4. Em **Modo de operação**, escolha **Demo** e clique em **Trocar para Demo**.
5. Feche as janelas do robô e do painel e abra de novo.

### 6. (Avançado) Modo produção: dinheiro de verdade

> [!CAUTION]
> No modo produção o robô compra e vende com o **seu dinheiro**, na sua conta real da Binance. Ele pode perder
> dinheiro. Use só valores que você aceita perder e só depois de acompanhar o robô por um bom tempo no papel e na Demo.

1. Em binance.com → **Gerenciamento de API**, crie uma chave só com **leitura** e **negociação Spot**. Deixe
   **desligados** saque e transferências; se possível, restrinja ao IP do seu computador.
2. Deixe no Spot **só o valor que o robô pode usar**: cada compra é uma porcentagem do USDT livre da conta.
3. No painel, cadastre a chave em **Conta real (Produção)** e clique em **Testar**: ele avisa se a chave puder sacar.
4. Em **Modo de operação**, escolha **Produção**, digite **OPERAR COM DINHEIRO REAL** e clique em **Trocar para Produção**.
5. Feche as janelas do robô e do painel e abra de novo. O robô confere a chave e só então começa.

Cada modo usa um banco de dados separado, então os históricos não se misturam.

## O painel

O painel (http://localhost:8050) se atualiza sozinho a cada 15 segundos e mostra:

- **Resumo:** patrimônio estimado, resultado total, resultado do dia e acerto das operações fechadas.
- **Carteira:** o dinheiro livre e cada moeda comprada, com o lucro ou prejuízo do momento. Clique em
  um ativo para ver o **gráfico de velas** dele, com as médias que o robô usa, as compras e vendas, o
  stop-loss e o take-profit. Dá para dar zoom e arrastar para os lados.
- **Última decisão do robô:** o que ele decidiu em cada par e o motivo, em linguagem simples.
- **Evolução do patrimônio:** gráfico com zoom e escolha do período (1 hora a tudo).
- **Comparação de estratégias:** tabela e gráfico das carteiras da comparação, quando ela está ligada.
- **Últimas operações:** cada compra e venda com preço, valor, resultado e motivo.

No botão **Configurações** abre uma janela com quatro seções:

- **Geral:** tema do painel (claro, escuro ou igual ao sistema), modo de operação (papel, demo ou produção),
  chaves de API de cada modo e os limites de cada ciclo (intervalo entre os ciclos, tamanho de cada compra e
  limite de perda diária). Trocar de modo só vale depois de religar o robô e o painel.
- **Pares analisados:** adicione ou remova moedas (até 20). Um par removido com posição aberta continua
  sendo vigiado até ser vendido.
- **Compra e venda:** filtro de tendência, filtro de mercado, horário da bolsa para ações tokenizadas,
  máximo de posições abertas e um resumo de quando o robô vende.
- **Estratégias:** escolha uma estratégia pronta (os campos mostram os valores dela) ou a **Estratégia
  customizada**, que libera o tamanho das velas (15 min a 4 h), o RSI máximo, as velas de confirmação, o
  stop-loss, o take-profit e a proteção de ganho.

Tudo, menos o modo de operação, vale **sem religar o robô**.

## Comparação de estratégias

A comparação roda **cinco carteiras simuladas** ao mesmo tempo, cada uma começando com 1.000 USDT, com os
mesmos preços e os mesmos pares do robô principal. Ela nunca envia ordens e não mexe no robô principal.

| Carteira | O que muda em relação à regra original |
|---|---|
| Regra original | nada: é a referência (velas de 15 min, RSI 70, stop 2%, take 4%) |
| 1h + RSI 60 + stop 4% / take 8% | velas de 1 hora, RSI máximo 60, stop-loss de 4% e take-profit de 8% |
| Proteção de ganho | depois de subir 1,5%, vende se o preço voltar para +0,2% |
| Velas de 1 hora | as mesmas regras, com velas de 1 hora |
| RSI máximo 60 | não compra com RSI em 60 ou mais |

Cada uma dessas estratégias também pode ser escolhida para o robô principal, no painel. As carteiras da
comparação ficam sem o filtro de mercado, para mostrar o que teria acontecido sem ele. Detalhes na seção
10b do [REGRAS.md](REGRAS.md).

## Configurações

O arquivo `config.json` guarda os valores de partida. O que pode ser mudado no painel passa a valer
pelo painel depois de salvo; o resto só muda editando o arquivo e religando o robô.

| Campo | Padrão | Para que serve | No painel? |
|---|---|---|---|
| `modo` | `papel` | `papel` simula; `demo` envia para a conta Demo; `producao` envia para a conta real | sim (vale ao religar) |
| `fonte_precos_no_modo_papel` | `producao` | de onde vêm os preços no modo papel (`producao` só lê, sem chaves) | não |
| `pares` | BTC e NVDAB | pares da primeira vez que o robô liga | sim |
| `intervalo_vela` | `15m` | tamanho das velas da estratégia | sim |
| `verificar_a_cada_segundos` | 15 | intervalo entre os ciclos | sim |
| `estrategia.media_rapida` / `media_lenta` | 9 / 21 | médias do cruzamento | não |
| `estrategia.rsi_maximo_para_comprar` | 70 | RSI a partir do qual não compra | sim |
| `estrategia.filtro_tendencia` / `media_tendencia` | ligado / 200 | só compra acima da média longa | sim |
| `estrategia.acoes_somente_no_horario_da_bolsa` | ligado | ações tokenizadas só no pregão americano | sim |
| `risco.percentual_do_saldo_por_operacao` | 10 | % do dinheiro livre em cada compra | sim |
| `risco.maximo_posicoes_abertas` | 5 | posições abertas ao mesmo tempo | sim |
| `risco.stop_loss_percentual` / `take_profit_percentual` | 2 / 4 | quedas e altas que forçam a venda | sim |
| `risco.perda_maxima_diaria_percentual` | 5 | perda no dia que pausa as compras | sim |
| `papel.saldo_inicial_usdt` / `taxa_percentual` | 1000 / 0,1 | saldo e taxa da simulação | não |
| `painel.porta` | 8050 | porta do painel no navegador | não |

A lista completa, com os limites de cada valor, está na seção 11 do [REGRAS.md](REGRAS.md).

## Ligar, parar e religar

- **Parar o robô:** `Ctrl+C` na janela dele **ou** crie um arquivo chamado `PARAR` (sem extensão) na pasta
  do projeto. Apague esse arquivo antes de ligar de novo, senão o robô para logo ao ligar.
- **Parar a comparação:** `Ctrl+C` na janela dela ou crie o arquivo `PARAR_COMPARACAO`.
- **Posições abertas continuam abertas** quando o robô para. Ao religar, ele as reconhece e continua
  cuidando delas.
- **Atenção:** stop-loss e take-profit só funcionam com o robô ligado. Com ele desligado, ninguém vigia as
  posições.
- Se a Binance não responder ao ligar, o robô espera e tenta de novo a cada minuto, em vez de fechar.

## Onde ficam os dados

Tudo fica na pasta `dados/`, que é só sua e não vai para o GitHub:

| Arquivo | O que guarda |
|---|---|
| `dados/robo_papel.db` | saldo simulado, posições, operações e histórico do modo papel |
| `dados/robo_demo.db` | o mesmo, para o modo Demo |
| `dados/robo_producao.db` | o mesmo, para o modo produção (conta real) |
| `dados/robo.log` | registro detalhado de tudo que o robô fez e por quê |
| `dados/comparacao/*.db` | uma carteira da comparação em cada arquivo |
| `dados/comparacao/comparacao.log` | registro da comparação |

Para **recomeçar do zero** no modo papel, pare o robô e apague `dados/robo_papel.db`.

## Estrutura do projeto

```
robo_trading/
├── iniciar_robo.py          liga o robô
├── abrir_painel.py          liga o painel no navegador
├── iniciar_comparacao.py    liga a comparação de estratégias
├── *.bat                    atalhos de dois cliques para o Windows
├── config.json              valores de partida (pares, estratégia, risco)
├── chaves.env.exemplo       modelo do arquivo de chaves da Demo
├── REGRAS.md                todas as regras do robô, em detalhe
├── bot/
│   ├── motor.py             ciclo principal, proteções e limites de risco
│   ├── estrategia.py        sinal de compra e venda (médias e RSI)
│   ├── indicadores.py       média exponencial e RSI
│   ├── filtro_mercado.py    filtro de mercado (BTC e maioria dos pares)
│   ├── mercado.py           horário da bolsa americana e ações tokenizadas
│   ├── exchange.py          conexão com a Binance (com a trava de somente leitura)
│   ├── corretoras.py        execução das ordens no papel e na Demo
│   ├── armazenamento.py     banco de dados SQLite
│   ├── comparacao.py        carteiras da comparação de estratégias
│   ├── config.py            leitura e validação das configurações (e a trava da conta Demo)
│   └── painel.py            painel no navegador
└── testes/
    └── teste_offline.py     testes sem internet, com uma Binance falsa
```

## Problemas comuns

| Problema | O que fazer |
|---|---|
| `python` não é reconhecido | Reinstale o Python marcando **"Add Python to PATH"** ou use `py` no lugar de `python`. |
| O robô fecha logo ao ligar | Veja se existe um arquivo `PARAR` na pasta e apague. A mensagem de erro também fica em `dados/robo.log`. |
| "Por segurança, este robô só opera na conta Demo" | O `url_api` do `config.json` foi alterado. Volte para `https://demo-api.binance.com`. |
| "O modo demo precisa das chaves" | Cadastre as chaves da Demo no painel (passo 5 dos primeiros passos). |
| "o robô NÃO vai ligar em produção" | A chave da conta real pode sacar ou transferir. Desligue essas permissões em binance.com → Gerenciamento de API. |
| Um par sumiu da lista ao ligar | Ele não existe na fonte de preços. Isso acontece, por exemplo, com ações tokenizadas indisponíveis na sua região. O log avisa. |
| O painel não abre | Confira se o `abrir_painel.py` está rodando e acesse http://localhost:8050. |
| O robô não compra nada | Veja o motivo em **Última decisão do robô**: filtro de tendência, filtro de mercado, RSI, limite diário ou máximo de posições. |

## Contribuir

Sugestões e correções são bem-vindas por **Pull Request**. Leia antes o [CONTRIBUTING.md](CONTRIBUTING.md):
ele explica o passo a passo e as regras de segurança que todo PR precisa respeitar. Antes de abrir o PR,
rode os testes no seu computador (`python -m testes.teste_offline`).
