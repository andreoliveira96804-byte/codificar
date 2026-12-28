# Backtest de rompimentos de 20 pregões em ações dos EUA

Seis estratégias de compra testadas com dados reais, de outubro de 2022 a dezembro de 2026. A pergunta: comprar rompimentos dá retorno líquido, e algum filtro melhora a regra simples?

**Resposta curta:** no teste final (até dezembro de 2025), a regra simples perdeu dinheiro e ficou muito atrás do SPY, o fundo que replica o S&P 500. Nenhum filtro a melhorou de forma robusta. O relatório completo está em [`relatorio/relatorio.md`](relatorio/relatorio.md).

## Como rodar

Você precisa de Python 3.13, de cerca de 2 GB livres e de uma chave da Massive (antiga Polygon) com histórico de ações.

Instale as dependências:

```bash
python3.13 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
```

Informe a chave. Ela fica só na variável de ambiente e não é gravada em arquivo:

```bash
export MASSIVE_API_KEY="sua-chave"
```

Rode as três etapas, nesta ordem:

```bash
./rodar.sh dados
```

```bash
./rodar.sh testes
```

```bash
./rodar.sh analise
```

- **`dados`** baixa preços, cadastro histórico, desdobramentos, proventos, VIX e taxa livre de risco, e monta o painel. Leva cerca de 20 minutos na primeira vez; depois usa o cache em `dados/`.
- **`testes`** confere os exemplos do protocolo e o simulador. Não usa a internet.
- **`analise`** roda as carteiras, a inferência, os testes secundários, a auditoria, os gráficos e o relatório. Leva cerca de 3 minutos em quatro núcleos. Na primeira vez ainda baixa barras de 1 minuto para conferir as aberturas.

**Atenção ao período:** o plano usado entrega uma janela móvel de cinco anos. Quem baixar os dados mais tarde não verá mais o começo de 2022, e os resultados mudam. Para reproduzir os mesmos números é preciso guardar a pasta `dados/`.

## Estudo das notas de teleconferência

Um segundo estudo pergunta se uma nota dada à teleconferência de resultados (*earnings call*) separa as ações que saltaram depois do balanço. O salto de preço é chamado de *gap*. São três partes, cada uma com um plano congelado antes de calcular os retornos definidos nele. O código recusa um arquivo diferente.

- **O dia do gap:** [`config/estudo_ect.yaml`](config/estudo_ect.yaml). Retorno por faixa de nota e rompimento no próprio dia.
- **Depois do gap:** [`config/estudo_ect_depois.yaml`](config/estudo_ect_depois.yaml). Os 60 pregões seguintes: como a ação anda, se e quando rompe, com qual das regras A–F e o que vem depois.
- **Operar o rompimento:** [`config/estudo_ect_operar.yaml`](config/estudo_ect_operar.yaml). Rompimento depois do *gap* com filtros de volume e de tendência, oito variantes, seis formas de vender e um canal de Keltner em gráficos de 5 minutos a um dia. O que foi acrescentado depois da primeira rodada fica separado no código, com `posterior` no nome.
- **Notas e resultados:** são particulares e não estão aqui. O código espera a planilha em `dados/ect/notas_ect.xlsx` e grava em `resultados/ect/`; as duas pastas ficam fora do git.

Com a planilha no lugar e as três etapas acima concluídas:

```bash
./rodar.sh ect
```

A primeira execução baixa os preços de 5 minutos dos dias dos eventos e dos meses em volta deles. As seguintes usam o cache. Para refazer só a terceira parte, que leva cerca de 2 minutos:

```bash
./rodar.sh operar
```

## Rompimentos em ações fortes

Um terceiro estudo aplica os rompimentos ao mercado inteiro, só em ações em tendência que subiram 50% ou mais em seis meses, e mede se o canal de Keltner tem relação com a continuidade. Plano: [`config/estudo_tendencia.yaml`](config/estudo_tendencia.yaml). Precisa só da etapa `dados`:

```bash
./rodar.sh tendencia
```

A continuação usa o crescimento de receita e lucro como filtro, com os balanços abertos da SEC e o dia em que cada um foi publicado. Plano: [`config/estudo_crescimento.yaml`](config/estudo_crescimento.yaml). O primeiro comando baixa os balanços (~8 min):

```bash
./rodar.sh balancos
```

```bash
./rodar.sh crescimento
```

A etapa seguinte mede a força relativa em dois níveis: ação contra o ETF do setor e ETF do setor contra o SPY. Plano: [`config/estudo_lideranca.yaml`](config/estudo_lideranca.yaml). O setor vem do código SIC; um arquivo local de listas temáticas, que não é publicado, tem prioridade:

```bash
./rodar.sh lideranca
```

## O que há em cada pasta

| Pasta | Conteúdo |
| --- | --- |
| `config/` | Regras congeladas antes de qualquer retorno, com a assinatura SHA-256 que impede mudanças acidentais, e as correções de dados feitas à mão |
| `src/rompimentos/` | Código |
| `tests/` | Testes automáticos com dados sintéticos |
| `resultados/` | Tabelas em CSV: operações, ordens, patrimônio diário, métricas, custos, eventos, auditoria e qualidade dos dados |
| `relatorio/` | Relatório em Markdown e em HTML, com os gráficos |
| `dados/` | Dados baixados. Fica fora do git porque pertence ao fornecedor |

`resultados/volumosos/` (todos os sinais e todas as ordens) também fica fora do git, pelo mesmo motivo. O comando `analise` recria os arquivos.

## O que faz cada módulo

| Etapa | Módulos |
| --- | --- |
| Dados | `massive` (acesso à API), `baixar`, `calendario`, `universo` (identidade dos papéis), `emissores`, `intradiario`, `ajustes`, `painel`, `terminais` |
| Regras e simulação | `protocolo`, `sinais`, `carteira`, `contexto` |
| Análise principal | `principal` (carteiras e inferência), `avaliacao` (métricas e estatística), `estudo` e `eventos` (estudo de eventos), `custos` |
| Testes secundários | `secundarios` |
| Notas de teleconferência | `ect` (base), `ect_analise` (dia do gap), `ect_depois` (os 60 pregões seguintes), `ect_carteiras` (regras A–F por faixa de nota, só com sinais depois do gap), `ect_auditoria` |
| Operar o rompimento | `ect_barras` (barras de 5 minutos), `keltner` (o canal em cada prazo gráfico), `ect_entradas` (sinais de compra), `ect_operar` (vendas e resultado de cada operação), `ect_operar_analise` (médias, intervalos e testes), `ect_conta` (conta simulada), `ect_faixa` (compra na faixa de abertura de 15 ou 30 minutos, com stop curto), `ect_media` (venda pela média móvel, com stop fixo) |
| Ações fortes | `tendencia` (sinais, simulador rápido, relação estatística e contas), `balancos` (receita e lucro da SEC), `crescimento` (filtro e resultados), `lideranca` (força relativa) |
| Verificação | `auditoria`, `abertura`, `robustez`, `qualidade` |
| Saída | `graficos`, `relatorio` |

## Termos usados

- **Rompimento:** a ação fecha acima da maior máxima dos 20 pregões anteriores.
- **ATR** (*average true range*): amplitude média diária do preço.
- **Canal de Keltner:** faixa em volta de uma média móvel, com largura medida em ATR.
- **Sharpe:** retorno acima do caixa dividido pela oscilação da carteira.
- **pb** (ponto-base): 0,01%.

Estudo com dados históricos, sem recomendação de investimento.
