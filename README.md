# Robô de trading — Binance Demo

Robô em Python que compra e vende automaticamente na conta **Demo** da Binance (dinheiro fictício).
Não precisa instalar nenhuma biblioteca: só o Python 3.10 ou mais novo.

> **Segurança:** esta versão só aceita o endereço da conta Demo (`https://demo-api.binance.com`).
> Se alguém trocar para o endereço da conta real, o robô se recusa a ligar.

## Como funciona

> A descrição completa de todas as regras (estratégia, stop-loss, take-profit, limites e falhas)
> está em [REGRAS.md](REGRAS.md).

A cada 15 segundos o robô:

1. Lê o preço atual e as velas de 15 minutos de cada par (cerca de 10 dias de histórico por par).
2. **Proteção:** se houver posição aberta e o preço cair 2% (stop-loss) ou subir 4% (take-profit), vende na hora.
3. **Estratégia:** quando uma vela fecha, compara a média rápida (9) com a lenta (21):
   - média rápida cruza **para cima**, o preço está acima da média de 200 velas (filtro de tendência)
     e o RSI está abaixo de 70 → **compra** com 10% do saldo;
   - média rápida cruza **para baixo** → **vende**.
   - Ações tokenizadas (TSLAB, NVDAB…) só compram no horário da bolsa americana.
   - O filtro de tendência e o horário da bolsa podem ser ligados e desligados no painel, em Configurações.
   - O **filtro de mercado** (Configurações → Regras de compra) pausa as compras novas quando o mercado de
     cripto como um todo está em queda. As vendas continuam normais.
   - Em Configurações → **Estratégia** dá para escolher uma estratégia pronta (as mesmas da comparação)
     ou ajustar à mão o tamanho das velas, o RSI máximo, o stop-loss, o take-profit e a proteção de ganho.
     Os números desta página são os da regra original.
4. **Limites:** no máximo 5 posições abertas (dá para mudar no painel, em Configurações); se perder 5% no dia, para de comprar até o dia seguinte.
5. Registra tudo no banco de dados local (`dados/`), que alimenta o painel.

Todos esses números ficam em `config.json` e você pode alterá-los.

No painel, clique em um ativo do quadro **Carteira** para ver o gráfico de velas dele com as médias e as operações do robô.

## Passo a passo

### 1. Instale o Python
Baixe em https://www.python.org/downloads/. No Windows, marque **"Add Python to PATH"** na instalação.

### Atalho no Windows
Dê dois cliques em **`INICIAR_ROBO.bat`** para ligar o robô e em **`ABRIR_PAINEL.bat`** para abrir o painel.
Se algo der errado, a janela fica aberta mostrando o erro.

### 2. Teste sem internet (opcional)
Abra o terminal na pasta do projeto e rode:
```
python -m testes.teste_offline
```
Todas as linhas devem mostrar `OK`.

### 3. Rode no modo papel (sem chaves)
Com `"modo": "papel"` em `config.json`, o robô usa preços reais da Binance Demo, mas simula as
ordens no seu computador com 1.000 USDT fictícios. É o jeito mais seguro de começar.
```
python iniciar_robo.py
```
Em outro terminal, abra o painel e acesse http://localhost:8050 no navegador:
```
python abrir_painel.py
```

### 4. Passe para o modo demo (ordens na conta Demo)
1. Entre em https://demo.binance.com com sua conta Binance.
2. Clique no ícone do perfil → **Demo Trading API** → crie uma chave.
   Deixe ativas apenas **leitura** e **negociação Spot**. Nunca ative saque.
3. Copie `chaves.env.exemplo` para `chaves.env` e cole a API Key e a Secret Key.
4. Em `config.json`, troque `"modo": "papel"` por `"modo": "demo"`.
5. Rode `python iniciar_robo.py` de novo.

O modo papel e o modo demo usam bancos de dados separados, então os históricos não se misturam.

## Como parar
- `Ctrl+C` no terminal do robô, **ou**
- crie um arquivo chamado `PARAR` (sem extensão) na pasta do projeto. Apague-o para poder ligar de novo.

Ao parar, as posições abertas **continuam abertas** na conta Demo. Ao religar, o robô as reconhece
e continua cuidando delas.

## Arquivos
| Arquivo | Para que serve |
|---|---|
| `config.json` | Pares, estratégia e limites de risco |
| `chaves.env` | Suas chaves da Demo (não compartilhe; o `.gitignore` impede que vá para o GitHub) |
| `iniciar_robo.py` | Liga o robô |
| `COMPARAR_ESTRATEGIAS.bat` | Liga a comparação ao vivo de 5 versões da estratégia, no papel (veja REGRAS.md, seção 10b) |
| `abrir_painel.py` | Abre o painel no navegador |
| `dados/robo.log` | Registro detalhado de tudo que o robô fez |
| `bot/estrategia.py` | Regras de compra e venda |
| `bot/motor.py` | Ciclo principal e regras de risco |

## Contribuir
Sugestões e correções são bem-vindas por **Pull Request**. Leia antes o [CONTRIBUTING.md](CONTRIBUTING.md):
ele explica como propor uma mudança e as regras de segurança que todo PR precisa respeitar.
Os testes (`python -m testes.teste_offline`) rodam sozinhos no GitHub em cada Pull Request.

## Avisos importantes
- Resultados na conta Demo não garantem resultados na conta real: na real há mais deslizamento de
  preço, liquidez diferente e o fator emocional.
- O par NVDABUSDT (Nvidia tokenizada) depende da disponibilidade de bStocks para a sua conta e região.
  Se ele não estiver disponível, o robô avisa ao ligar. Basta tirá-lo da lista em `config.json`.
- Isto é uma ferramenta de estudo, não uma recomendação de investimento.
