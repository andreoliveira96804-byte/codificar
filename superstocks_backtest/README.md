# Backtest: Superstocks + Episodic Pivot + pullback nas médias 9/21

Backtest (simulação com dados do passado) de uma estratégia de momentum inspirada em Jesse Stine:

1. **Gatilho semanal.** A ação passou semanas parada e, com volume forte, salta acima da média de 30 semanas. Esse salto é o *Episodic Pivot* (EP, "pivô episódico"): uma notícia, quase sempre um balanço, que muda o patamar do papel.
2. **Entrada diária.** Em vez de comprar o salto, espera o primeiro recuo (*pullback*) até a média de 9 ou de 21 dias e compra quando o preço volta a subir.
3. **Risco e saída.** Stop abaixo da mínima do recuo, risco de até 1,5% do capital por operação e três regras de saída.

O programa testa 3 entradas × 3 saídas em uma carteira com caixa único, compara com comprar e segurar o SPY (fundo que replica o S&P 500) e audita a DELL em detalhe. Também responde se [ancorar a VWAP no dia do gap](#a-vwap-ancorada-no-dia-do-gap-ajuda) melhora a entrada. As siglas estão no [glossário](#glossário).

## Como rodar

Precisa do Python 3.11 ou mais novo.

```bash
pip install -r requirements.txt
```

```bash
python rodar_backtest.py
```

A primeira execução baixa cerca de 630 papéis do Yahoo Finance e leva uns 40 segundos. As seguintes usam a pasta `cache`, levam uns 10 segundos e repetem exatamente os mesmos números. Para atualizar os dados, apague essa pasta.

Toda regra é uma opção de linha de comando. A lista completa sai com `python rodar_backtest.py --help`, e cada parâmetro está explicado em [`superstocks/config.py`](superstocks/config.py). Exemplos:

```bash
python rodar_backtest.py --universo DELL,NVDA,PLTR
```

```bash
python rodar_backtest.py --max-entradas 2 --stop-tipo atr
```

```bash
python rodar_backtest.py --modo-ep B
```

Esse último define o Episodic Pivot pelo balanço (Modo B) e leva uns 5 minutos na primeira vez, porque baixa o histórico de resultados de cada empresa.

A DELL entra sempre, em qualquer universo. Tudo é salvo em `resultados/`:

| Arquivo | Conteúdo |
|---|---|
| `comparativo.csv` | as 9 combinações e o SPY |
| `dell_2025_2026.png` e `dell_trades.csv` | gráfico anotado e log de operações da DELL |
| `trades.csv` | todas as operações de todas as combinações |
| `curvas_patrimonio.png` | evolução do patrimônio |
| `dell_vwap_2min.png` | compra da DELL em barras de 2 minutos, só com `--vwap 2min` |

## Resultado com as regras padrão

S&P 500 + DELL, de 02/01/2020 a 24/12/2026, US$ 100 mil, custos de 0,10% de slippage + 0,05% de corretagem por lado. Foram 394 gatilhos semanais.

| Entrada | Saída | Retorno | CAGR | Max DD | Win rate | Payoff | Profit factor | Sharpe | R médio | Trades | Exposição |
|---|:-:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| EMA 9 | A | 7,5% | 1,0% | -25,9% | 29,1% | 2,56 | 1,05 | 0,14 | 0,03 | 261 | 46% |
| EMA 9 | B | 9,5% | 1,3% | -31,0% | 24,9% | 3,21 | 1,06 | 0,16 | 0,09 | 221 | 59% |
| EMA 9 | C | 100,0% | 10,4% | -29,0% | 18,5% | 8,19 | 1,86 | 0,60 | 1,02 | 135 | 75% |
| EMA 21 | A | 0,8% | 0,1% | -34,0% | 24,6% | 3,08 | 1,01 | 0,08 | 0,05 | 264 | 40% |
| EMA 21 | B | -7,5% | -1,1% | -33,8% | 21,2% | 3,51 | 0,94 | 0,00 | 0,08 | 231 | 54% |
| EMA 21 | C | 60,0% | 7,0% | -35,4% | 15,2% | 8,37 | 1,50 | 0,41 | 0,62 | 158 | 70% |
| Combinada | A | 7,0% | 1,0% | -25,9% | 29,1% | 2,55 | 1,05 | 0,14 | 0,03 | 261 | 46% |
| Combinada | B | 8,9% | 1,2% | -31,0% | 24,9% | 3,20 | 1,06 | 0,16 | 0,09 | 221 | 59% |
| Combinada | C | 100,3% | 10,5% | -29,0% | 18,7% | 8,16 | 1,87 | 0,60 | 1,03 | 134 | 75% |
| **SPY (comprar e segurar)** | – | **153,8%** | **14,3%** | -33,7% | – | – | – | 0,77 | – | – | 100% |

- **Saída A:** 2 fechamentos diários seguidos abaixo da EMA 21.
- **Saída B:** fechamento semanal abaixo da SMA 10 semanal (a "Magic Line").
- **Saída C:** fechamento semanal abaixo da SMA 30 semanal. Ela também funciona como teto de proteção das saídas A e B.

![Patrimônio de cada combinação contra o SPY](resultados/curvas_patrimonio.png)

### O que a tabela diz

- **Nenhuma combinação superou o SPY.** A melhor rendeu 10,5% ao ano, contra 14,3%.
- **A saída C foi a melhor nas três entradas**, porque deixa os poucos vencedores correrem. Ela ganha em apenas 1 de cada 5 a 7 operações, mas o ganho médio é cerca de 8 vezes a perda média.
- **O resultado depende de poucas operações.** Só a Intel (comprada a 23,67 em agosto de 2025 e vendida a 94,44 em outubro de 2026) responde por 59% do lucro da melhor combinação.
- **E depende de sorte na fila do caixa.** Quando o dinheiro não dá para todos os sinais, o programa prioriza o EP mais forte. Sorteando essa prioridade 440 vezes, a melhor combinação rendeu de 0,0% a 12,6% ao ano, com mediana de 4,8%. Nenhum sorteio, em nenhuma combinação, alcançou o SPY.
- **"Combinada" é quase igual a "EMA 9".** Depois do salto a EMA 9 fica acima da EMA 21, então o preço em queda encontra a 9 primeiro.
- **O teto de 20% por ativo manda mais que o risco de 1,5%.** Na mediana, o stop fica a 3,4% do preço de compra. Com 20% do capital na posição, o risco real é de uns 0,7%. Em 96% das operações foi o teto que definiu o tamanho.

### O que muda ao trocar uma regra

CAGR da entrada Combinada, mudando uma opção por vez:

| Opção | Saída A | Saída B | Saída C |
|---|--:|--:|--:|
| regras padrão | 1,0% | 1,2% | 10,5% |
| `--max-entradas 2` (uma reentrada após ser estopado) | 4,3% | 1,7% | 4,3% |
| `--stop-tipo atr` (0,5 × ATR abaixo da mínima) | 6,2% | 5,5% | 10,2% |
| `--gatilho fechamento` (compra após o fechamento positivo) | 0,3% | 1,0% | 4,9% |
| `--tipo-media SMA` | -0,5% | 3,5% | 10,0% |
| `--parcial` (vende 1/3 em +3R, só na saída A) | 1,1% | 1,2% | 10,5% |
| `--base-margem 0` (base só com semanas abaixo da SMA 30) | 2,9% | 4,0% | 1,1% |
| `--modo-ep B` (EP definido pelo balanço) | -0,9% | 3,2% | 1,4% |

A saída C cai de 10,5% para 1,1% com uma única mudança na definição da base. Um resultado que oscila tanto com um ajuste pequeno é frágil: escolher a melhor linha dessa tabela seria escolher sorte, não vantagem.

## Teste de sanidade: DELL

![Gatilho, compras, stops e saídas da DELL em 2025 e 2026](resultados/dell_2025_2026.png)

**O gatilho foi reconhecido na semana certa.** A DELL divulgou o balanço em 26/02/2026, depois do fechamento. No dia 27/02 saltou 21,9% com 3,6 vezes o volume médio, e a semana fechou em 148,08, acima da SMA 30 semanal (132,39). O sinal só passa a existir nesse fechamento.

**A captura do movimento dependeu da média:**

| Entrada | Toque na média | Compra | Stop inicial | Venda | Retorno | R |
|---|---|---|--:|---|--:|--:|
| EMA 9 e Combinada, qualquer saída | 09/03/2026 | 10/03 a 146,85 | 140,31 | 10/03 a 140,17 (stop) | -4,6% | -1,04 |
| EMA 21, saída A | 31/03/2026 | 01/04 a 168,16 | 154,59 | 17/07 a 376,47 | +124,0% | 15,38 |
| EMA 21, saída B | 31/03/2026 | 01/04 a 168,16 | 154,59 | 03/08 a 397,28 | +136,8% | 16,96 |
| EMA 21, saída C | 31/03/2026 | 01/04 a 168,16 | 154,59 | 09/11 a 337,01 | +101,3% | 12,57 |

Na EMA 9 o preço superou a máxima do candle de toque, acionou a compra e no mesmo pregão caiu até 137,50, abaixo do stop. Como vale "o primeiro pullback válido", o gatilho foi gasto ali. Duas opções fazem as três entradas pegarem o movimento:

- `--max-entradas 2` recompra em 11/03 a 147,04 e termina com +156% (saída A), +171% (B) ou +130% (C). Na carteira inteira, porém, essa opção piora a saída C, como mostra a tabela anterior.
- `--stop-tipo atr` põe o stop em 137,45 e evita a venda por 5 centavos. Funcionou, mas por muito pouco.

Os preços são os mesmos do TradingView (ajustados por desdobramento, não por dividendos), para você poder conferir no gráfico.

## A VWAP ancorada no dia do gap ajuda?

A **VWAP** (*Volume Weighted Average Price*) é o preço médio ponderado pelo volume. Ancorada no dia do gap, ela mostra quanto pagou, em média, quem comprou depois da notícia. A regra testada:

1. Ancorar a VWAP às 9:30 do dia do gap, o pregão com o maior salto na abertura dentro da semana do gatilho.
2. Esperar o preço recuar e perder a VWAP: uma barra de 2 minutos fecha abaixo dela.
3. Comprar no *reclaim* (a retomada): outra barra fecha acima, e a compra sai na abertura da barra seguinte.
4. Pôr o stop 1 centavo abaixo da mínima do dia até aquele momento.

**A regra completa não ajudou.** CAGR (retorno médio por ano) de 03/01/2022 a 24/12/2026, com os mesmos 283 gatilhos para todas as entradas:

| Entrada | Saída A | Saída B | Saída C | Distância do stop | Estopadas no dia da compra |
|---|--:|--:|--:|--:|--:|
| EMA 9 | -1,9% | -0,3% | 8,7% | 3,2% | 4% |
| EMA 21 | -0,6% | -0,7% | 8,9% | 3,3% | 7% |
| VWAP, barras diárias | -2,0% | -0,9% | 2,0% | 3,4% | 4% |
| **VWAP, reclaim em 2 minutos, stop na mínima do dia** | **-2,7%** | **-5,0%** | **-1,4%** | **1,0%** | **49%** |
| VWAP, reclaim em 2 minutos, stop abaixo do recuo | -0,5% | -1,8% | 4,3% | 1,9% | 19% |

No mesmo período o SPY rendeu 10,8% ao ano. As duas últimas colunas contam todos os sinais, mesmo os que ficaram sem caixa; a distância é a mediana.

O que cada peça da regra faz:

- **O nível (a VWAP) empata com as médias.** Desde 2020, com barras diárias, comprar nela rendeu por gatilho de 0,1 a 1,1 ponto percentual a mais que comprar na EMA 9, conforme a saída. A margem de erro é maior que essa vantagem.
- **O gatilho (o reclaim em 2 minutos) não fez diferença clara.** Com o mesmo tipo de stop, ele ficou à frente da compra na VWAP com barras diárias na saída A e atrás na B. Na C, depende da medida: rendeu mais na carteira e menos na média por operação.
- **O stop (a mínima do dia) fica perto demais.** A 1% da compra, ele cai dentro da oscilação normal do dia: metade das operações é estopada no mesmo pregão, e só 4% a 10% terminam com lucro. Além disso, entrar e sair custa 0,3%, quase um terço do que a operação arrisca. Com `--stop-reclaim pullback`, o stop vai para 0,5% abaixo da mínima do recuo, como nas outras entradas, e as três saídas melhoram.

E boa parte da distância entre as linhas é sorte na fila do caixa. Sorteando a prioridade 90 vezes, a saída C foi de -2,6% a 11,8% ao ano na EMA 9 e de -2,7% a 12,0% na VWAP com barras diárias. A regra completa não passou de 0,0% em nenhuma saída.

### A DELL em barras de 2 minutos

![Compras da DELL no reclaim da VWAP, no gráfico diário e em barras de 2 minutos](resultados/vwap_2min/dell_vwap_2min_4_entradas.png)

Em 03/03/2026 a barra das 9:46 fechou abaixo da VWAP, a das 10:02 fechou acima e a compra saiu às 10:04, a 146,91. O stop, em 145,40, foi atingido 12 minutos depois.

O gráfico usa `--max-entradas 4`, para mostrar o que acontece com quem insiste: três stops seguidos (-1,2%, -1,9% e -3,1%) e, na quarta compra, em 11/03 a 147,67, o movimento inteiro: +155% na saída A, +170% na B ou +129% na C. A DELL foi a exceção. Na carteira toda, insistir até 4 vezes rendeu -2,1%, -4,7% e -1,6% ao ano.

### E só com gaps grandes?

Uma semana pode virar gatilho sem gap nenhum, apenas subindo durante os pregões. Com `--ep-gap-min 0.10`, que exige um gap de abertura de pelo menos 10%, sobram 78 gatilhos:

| Entrada | Saída A | Saída B | Saída C |
|---|--:|--:|--:|
| EMA 9 | 1,2% | 1,1% | 3,3% |
| EMA 21 | 6,2% | 5,3% | 5,7% |
| VWAP, barras diárias | 2,4% | 4,9% | 7,3% |
| VWAP, reclaim em 2 minutos, stop na mínima do dia | 2,2% | 2,4% | 8,9% |
| VWAP, reclaim em 2 minutos, stop abaixo do recuo | 6,5% | 7,8% | 12,8% |

A última linha foi a única a superar o SPY, e só na saída C (12,8% contra 10,8% ao ano). É uma **hipótese para acompanhar daqui em diante, não uma vantagem comprovada**. São só 51 a 67 operações, e o corte de 10% foi escolhido depois de ver os dados. Sem as 3 maiores operações, o ganho médio por gatilho dela cai de 2% a 4% para quase zero.

### Como rodar com a VWAP

Com barras diárias, bastam os dados do Yahoo:

```bash
python rodar_backtest.py --vwap diario
```

Para as barras de 2 minutos o Yahoo não serve, porque só guarda os últimos 60 dias. O programa usa a [Massive](https://massive.com) (antiga Polygon.io), que exige uma chave de API (a senha que identifica o seu programa). Em dezembro de 2026, o plano pago de entrada dava 5 anos de histórico, e o gratuito, 2 anos e 5 consultas por minuto. Os resultados acima usam 5 anos. No gratuito, que não testei, a primeira execução deve levar perto de meia hora por causa desse limite.

A chave fica só no seu computador, em uma variável de ambiente. No Linux ou no Mac:

```bash
export MASSIVE_API_KEY=sua_chave
```

No PowerShell do Windows:

```powershell
$env:MASSIVE_API_KEY = "sua_chave"
```

Depois:

```bash
python rodar_backtest.py --vwap 2min --resultados resultados/vwap_2min
```

Com menos histórico, ajuste o começo. Por exemplo, para 2 anos:

```bash
python rodar_backtest.py --vwap 2min --inicio-2min 2025-01-02 --resultados resultados/vwap_2min
```

## Onde está cada regra

| Regra | Onde |
|---|---|
| Parâmetros, todos em um lugar | `superstocks/config.py` |
| Preços, composição histórica do S&P 500 e balanços | `superstocks/dados.py` |
| Médias, ATR e barras semanais sem look-ahead | `superstocks/indicadores.py` |
| As 4 condições do gatilho semanal | `setup_semanal`, em `superstocks/sinais.py` |
| Pullback, gatilho de compra e stop inicial | `buscar_entrada`, em `superstocks/sinais.py` |
| VWAP ancorada no dia do gap | `vwap_ancorada`, em `superstocks/sinais.py` |
| Reclaim em barras de 2 minutos e os dados da Massive | `superstocks/intradiario.py` |
| Tamanho da posição, caixa e custos | `Carteira`, em `superstocks/simulador.py` |
| Ordem dos eventos no dia, stops e saídas A, B e C | `simular`, em `superstocks/simulador.py` |
| Métricas, relatório e gráficos | `metricas.py`, `relatorio.py` e `graficos.py` |

## Onde o pedido permitia mais de uma leitura

| Ponto | O que o código faz | Como mudar |
|---|---|---|
| Base "majoritariamente abaixo ou próxima" da SMA 30 | mais de 50% das semanas fecharam no máximo 5% acima dela, na melhor janela de 8 a 20 semanas | `--base-fracao-min`, `--base-margem` |
| SMA 30 "achatada ou subindo" | variação de pelo menos -1% em 4 semanas | `--inclinacao-min` |
| Volume médio | inclui a barra atual, como no TradingView | |
| "Mínima da barra do EP" | a mínima da barra semanal | `--minima-ep diaria` |
| Início do recuo | a máxima mais recente desde a semana do EP | |
| Gatilho novo dentro da janela | substitui o anterior e reinicia os 30 pregões | `--janela-pregoes` |
| Gatilho de compra | ordem na máxima do candle de toque; se o papel abre acima dela, paga a abertura | `--gatilho fechamento` |
| Falta de caixa | prioridade para o EP mais forte; sem alavancagem; ignora o sinal se o caixa cobre menos da metade da posição | `--caixa-minimo` |
| Corretagem | 0,05% por lado, além do slippage de 0,10% | `--corretagem` |
| "Dia do gap" | o pregão com o maior gap de abertura na semana do gatilho, mesmo que pequeno | `--ep-gap-min` |
| "Reclaim" da VWAP | fechamento de uma barra de 2 minutos abaixo e, depois, de outra acima; no máximo uma compra por pregão | |
| "Stop na mínima do dia" | a mínima até o momento da compra, pois a do dia inteiro ainda não existe | `--stop-reclaim` |
| Modo B | lucro por ação 40% maior que um ano antes, ou 10% acima da estimativa. O Yahoo não informa surpresa de receita | `--eps-crescimento-min`, `--surpresa-min` |

## Por que não há look-ahead

*Look-ahead bias* é usar no passado uma informação que só existiu depois. As defesas:

- **Semana.** A barra semanal só existe depois do último pregão da semana (quinta-feira, se a sexta for feriado). De segunda a quinta, o código enxerga a semana anterior.
- **Dia.** O sinal usa o fechamento e a ordem só executa no pregão seguinte. As saídas decididas no fechamento vendem na abertura do dia seguinte.
- **Universo.** Cada ação só gera gatilho enquanto era de fato membro do S&P 500. A exceção é a DELL, incluída a pedido no período todo.
- **Balanços.** Vale a data e a hora da divulgação. O que sai a partir do meio-dia só conta no pregão seguinte.
- **Barras de 2 minutos.** O sinal usa o fechamento de uma barra e a compra sai na abertura da seguinte. O stop só conhece a mínima do dia até ali.
- **Teste.** Cortar os dados em qualquer data não pode mudar nada do que foi decidido até ali. Isso está em `tests/` com dados sintéticos e também foi conferido com dados reais: 7.595 cortes, dos quais 5.094 no meio do pregão, e nenhuma diferença.

## Limitações

- **Sobrevivência.** O Yahoo apaga empresas compradas ou falidas: 57 papéis ficam sem dados, e a cobertura é de 94,6% dos dias em que alguma ação era membro do índice. Refiz o teste acrescentando 36 deles com dados de outra fonte, que só começam em 2022, e o CAGR mudou no máximo 0,8 ponto percentual. Os outros 21 saíram do índice até abril de 2022 e não puderam ser conferidos.
- **Só empresas grandes.** O S&P 500 não tem as small caps em que Stine garimpava. Dá para passar uma lista própria em `--universo`, mas uma lista feita hoje com as vencedoras conhecidas infla o resultado.
- **Ordem dos preços no dia da compra.** A barra diária não diz se a mínima veio antes ou depois da compra. O código usa a hipótese do TradingView (o preço visita primeiro o extremo mais próximo da abertura), que acertou 29 de 30 casos conferidos com barras de 1 minuto.
- **Execução em 2 minutos.** O teste supõe os mesmos 0,10% de slippage a qualquer hora. Quase metade das compras no reclaim sai na primeira meia hora do pregão, quando o custo real costuma ser maior.
- **Caixa parado rende zero e não há impostos.** Juros sobre o caixa ajudariam um pouco a estratégia. Com 3% ao ano, somariam cerca de 0,8 ponto na saída C e 1,6 na saída A, o que não muda a conclusão.
- **Um só período.** São sete anos, quase todos de alta. Nada aqui é recomendação de investimento.

## Testes

```bash
python -m pytest
```

São 70 testes com dados sintéticos, sem internet, em menos de 20 segundos.

## Glossário

| Termo | Significado |
|---|---|
| **ATR** | *Average True Range*, amplitude média verdadeira: quanto o papel costuma oscilar por dia |
| **Buy & Hold** | comprar e segurar até o fim do período |
| **CAGR** | *Compound Annual Growth Rate*: retorno médio por ano, com juros compostos |
| **EMA** | *Exponential Moving Average*, média móvel exponencial: dá mais peso aos preços recentes |
| **EP** | *Episodic Pivot*, pivô episódico: salto de preço e volume provocado por uma notícia |
| **EPS** | *Earnings Per Share*, lucro por ação |
| **Exposição** | parcela do patrimônio investida em ações, na média do período |
| **Gap** | salto entre o fechamento de um pregão e a abertura do seguinte |
| **Max DD** | *Maximum Drawdown*: maior queda do patrimônio entre um topo e o fundo seguinte |
| **Payoff** | ganho médio dividido pela perda média |
| **Profit factor** | soma dos ganhos dividida pela soma das perdas; acima de 1 há lucro |
| **R** | risco inicial da operação. Ganhar 3R é ganhar três vezes o que o stop previa perder |
| **Reclaim** | retomada: o preço perde um nível e volta a fechar acima dele |
| **Sharpe** | retorno por unidade de oscilação, anualizado (aqui, com taxa livre de risco igual a zero) |
| **Slippage** | diferença entre o preço esperado e o executado |
| **SMA** | *Simple Moving Average*, média móvel simples |
| **SPY** | ETF (*Exchange-Traded Fund*, fundo negociado em bolsa) que replica o S&P 500 |
| **Stop** | preço que encerra a operação para limitar a perda |
| **VWAP** | *Volume Weighted Average Price*: preço médio ponderado pelo volume. Ancorada em um dia, soma só o que foi negociado a partir dele |
| **Win rate** | porcentagem de operações com lucro |
