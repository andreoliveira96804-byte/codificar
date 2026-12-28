# Rompimentos de 20 pregões em ações dos EUA: o que o teste mostrou

Teste final de 17/10/2022 a 31/12/2025. Seis contas separadas de US$ 100 mil, custo de 10 pontos-base por lado, saída fixa após 10 pregões.

| Regra | Operações | Exposição média | CAGR | Sharpe líquido | Δ Sharpe contra A | IC 95% da Δ | p ajustado | Drawdown máximo | Taxa de acerto | Ganho/perda | Expectativa por operação |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A** · Máxima de 20 pregões | 737 | 90% | −4,4% | −0,30 | – | – | – | −37,3% | 50,7% | 0,94 | −0,09% |
| **B** · A + volume | 738 | 89% | 9,8% | 0,31 | +0,61 | −0,23 a 1,52 | 0,71 | −36,1% | 50,4% | 1,14 | +0,54% |
| **C** · A + tendência | 737 | 90% | −4,2% | −0,31 | −0,01 | −0,47 a 0,45 | 1,00 | −33,0% | 50,9% | 0,93 | −0,11% |
| **D** · A + contração do ATR | 498 | 57% | −9,1% | −1,10 | −0,81 | −2,12 a 0,39 | 0,71 | −36,4% | 41,4% | 0,97 | −0,69% |
| **E** · Reteste da resistência | 734 | 89% | 24,6% | 0,98 | +1,27 | 0,36 a 2,14 | 0,025 | −27,4% | 56,3% | 1,14 | +1,03% |
| **F** · A + consolidação | 730 | 88% | 3,1% | −0,08 | +0,22 | −1,01 a 1,29 | 1,00 | −13,2% | 50,7% | 1,05 | +0,13% |

No mesmo período, o caixa rendeu 4,8% ao ano e o SPY comprado, 23,3% ao ano, com Sharpe de 1,10.

**Como ler a tabela**

- **Exposição média:** parte do patrimônio aplicada em ações, na média dos dias.
- **CAGR** (*compound annual growth rate*): retorno anual composto.
- **Sharpe:** retorno acima do caixa dividido pela oscilação da carteira. Abaixo de zero, a carteira rendeu menos que o caixa.
- **Δ Sharpe contra A:** Sharpe da regra menos o Sharpe da regra A. É a medida principal do estudo.
- **IC 95%** (intervalo de confiança): faixa de valores compatíveis com os dados. Se inclui o zero, a diferença pode ser acaso.
- **p ajustado:** chance de aparecer uma diferença desse tamanho se ela não existisse, já corrigida pelas cinco comparações (método de Holm). O limite usual é 0,05.
- **Drawdown:** queda desde o pico anterior do patrimônio.
- **Ganho/perda:** ganho médio dividido pela perda média.
- **Expectativa:** retorno líquido médio por operação.
- **Ponto-base (pb):** 0,01%. **SPY:** fundo que replica o índice S&P 500. **p.p.:** ponto percentual.

**O que cada regra compra**

- **Regra A:** a ação que fechou acima da maior máxima dos 20 pregões anteriores. Essa máxima é a "resistência".
- **Regra B:** o mesmo, só se o volume do dia for pelo menos o dobro da média dos 20 pregões anteriores.
- **Regra C:** o mesmo, só se o fechamento estiver acima das médias de 50 e de 200 pregões.
- **Regra D:** o mesmo, só se a ação vinha calma: ATR (*average true range*, a amplitude média diária) pelo menos 20% abaixo do seu próprio nível recente.
- **Regra E:** não compra no rompimento. Espera até cinco pregões o preço voltar à resistência e se sustentar nela.
- **Regra F:** o mesmo que a regra A, só se a ação passou os 15 pregões anteriores de lado, numa faixa de até 8%.

Todas compram na abertura do pregão seguinte à confirmação e vendem dez pregões depois.

## Conclusão

No teste final, comprar rompimentos de 20 pregões não compensou, e nenhum dos cinco filtros melhorou a regra simples de forma robusta.

- **A regra A, a mais simples, rendeu −13,3%**, contra +16,0% do caixa e +95,4% do SPY. O número depende muito do dia em que a conta começa: em 11 datas de início, foi de −18,6% a +59,0%. Em nenhuma alcançou o SPY.
- **A regra E, do reteste, foi a única com diferença estatística:** Δ Sharpe de +1,27, com p ajustado de 0,025. Ela também ficou acima da regra A nas 11 datas de início. Três checagens, porém, enfraquecem o resultado:
    - a data registrada foi a mais favorável das 11: na média a vantagem cai para +0,59, e somando as contas ela deixa de ser significativa;
    - nos mesmos 63.117 rompimentos, esperar o reteste rendeu praticamente o mesmo que comprar logo;
    - em 2026 a diferença foi de −0,18, num intervalo largo demais para confirmar ou descartar.
- **Nenhuma regra superou o SPY com evidência estatística.** A regra E chegou mais perto: rendeu 24,6% ao ano, contra 23,3%, mas oscilou mais, e o Sharpe ficou em 0,98, contra 1,10.

As outras datas de início são uma checagem que fiz depois de ver o resultado, fora do protocolo.

**Cobertura menor que a pedida.** O plano de dados entrega cinco anos, e a decisão foi usar só eles. Desenvolvimento (2010–2018) e validação (2019–2021) ficaram sem resultado. O teste final começa em outubro de 2022, e não em janeiro, porque antes disso faltam os 200 pregões de histórico exigidos. São 3,2 anos, tempo curto para separar diferenças pequenas do acaso.

**Neste relatório:** [Respostas às cinco perguntas](#respostas-às-cinco-perguntas) · [Resultados completos do teste final](#resultados-completos-do-teste-final) · [Custos: o que muda a 50 pb por lado](#custos-o-que-muda-a-50-pb-por-lado) · [Qualidade dos sinais, sem o efeito da carteira](#qualidade-dos-sinais-sem-o-efeito-da-carteira) · [Bloco adicional: 2026](#bloco-adicional-2026) · [Testes secundários](#testes-secundários) · [Checagens que fiz depois de ver os resultados](#checagens-que-fiz-depois-de-ver-os-resultados) · [Dados e execução](#dados-e-execução) · [Auditoria](#auditoria) · [Limitações](#limitações) · [Arquivos](#arquivos) · [Fontes](#fontes)

## Respostas às cinco perguntas

### 1. A estratégia de 20 pregões superou o caixa e o SPY com exposição comparável?

Não.

|  | Retorno total | CAGR | Sharpe | Drawdown máximo |
| --- | ---: | ---: | ---: | ---: |
| Regra A | −13,3% | −4,4% | −0,30 | −37,3% |
| Caixa | 16,0% | 4,8% | indefinido | 0,0% |
| SPY com a mesma exposição da regra A | 70,5% | 18,2% | 0,93 | −15,6% |
| SPY comprado | 95,4% | 23,3% | 1,10 | −18,8% |

O Sharpe da regra A ficou 1,23 abaixo do SPY com a mesma exposição (IC de −2,06 a −0,34). Contra o caixa a evidência é mais fraca: o IC do Sharpe vai de −1,34 a 0,72, então o período não prova que a regra perca sempre.

Olhar todos os 97.987 sinais, e não só os 737 comprados, leva à mesma resposta. Eles renderam em média +0,26% em 10 pregões, 0,44 p.p. a menos que o SPY nas mesmas datas (IC de −0,87 a −0,01 p.p.).

O resultado da conta depende muito do dia em que ela começa. Em 11 datas de início seguidas, a regra A rendeu entre −18,6% e +59,0%, em média +19,2%: perto do caixa (15,9% no mesmo intervalo) e abaixo do SPY (83,0%) em todas.

Em 2026 a regra A rendeu 21,6%, acima do SPY (8,8%) e do caixa (3,7%). É menos de um ano, e a diferença de Sharpe contra o SPY com a mesma exposição pode ser zero (+0,63, IC de −1,45 a 2,40).

### 2. Qual filtro acrescentou retorno ajustado ao risco e qual apenas reduziu a exposição?

Só a regra E passou no critério estatístico depois das cinco comparações, com as ressalvas acima. Nenhuma outra se distingue da regra A.

- **Regra E, reteste:** Δ Sharpe de +1,27 (IC de 0,36 a 2,14). Contra o SPY com a mesma exposição, a diferença é de +0,13 e pode ser zero (IC de −0,62 a 0,81).
- **Regra B, volume:** Δ de +0,61, compatível com zero (IC de −0,23 a 1,52), e invertida em 2026 (−1,69). Nas mesmas datas, os sinais com volume alto renderam o mesmo que os rejeitados.
- **Regra C, tendência:** igual à regra A (−0,01). O filtro aceita 80% dos sinais, então muda pouco.
- **Regra D, contração do ATR:** a única que reduziu a exposição de verdade (57%, contra 90% da regra A), e ainda piorou o resultado: −9,1% ao ano.
- **Regra F, consolidação:** cortou a volatilidade pela metade (11,3%, contra 22,2%) com a mesma exposição, mas rendeu menos que o caixa. Δ de +0,22, inconclusiva.

### 3. Esperar o reteste compensou os movimentos perdidos?

Não, quando se compara o mesmo rompimento nas duas políticas, com a mesma data de saída. Os dois efeitos se anulam:

| O que aconteceu | Parcela dos rompimentos | Comprar logo (A) rendeu | Esperar (E) rendeu | Efeito na média geral |
| --- | ---: | ---: | ---: | ---: |
| Voltou ao nível e E comprou | 39,7% | +0,40% | +0,33% | −0,03 p.p. |
| Furou o nível e E desistiu | 42,7% | −1,16% | +0,18% | +0,57 p.p. |
| Subiu sem voltar e E perdeu o movimento | 17,7% | +3,32% | +0,19% | −0,55 p.p. |

Evitar os rompimentos que falharam ajudou, e perder os que dispararam custou quase o mesmo. A diferença média ficou em −0,01 p.p. (IC de −0,41 a 0,44 p.p.). Quando a regra E não compra, o dinheiro rende juros de caixa: é o ganho pequeno que aparece nas duas últimas linhas.

As compras feitas no reteste também não foram melhores. O preço saiu, em média, 0,09% acima da compra imediata, a taxa de acerto foi de 50,8% (contra 51,6% comprando logo) e a relação ganho/perda, de 1,09 (contra 1,09).

### 4. O resultado depende de custos muito baixos, de um único período ou de poucos trades excepcionais?

Depende, em todas as regras que ganharam alguma coisa.

- **Custos:** mesmo sem custo nenhum, a regra A renderia só 0,1% ao ano. A 50 pb por lado, só a regra E continua positiva, com 4,0% ao ano, abaixo do caixa, e o p ajustado dela contra a regra A sobe para 0,055, acima do limite de 0,05.
- **Período:** as regras A, B, C e D perderam entre 20% e 30% em 2025. A regra E ficou positiva em todos os anos, mas a vantagem sobre a regra A não se repetiu em 2026.
- **Data de início:** é a maior fragilidade. Começar a conta de 1 a 10 pregões depois muda o retorno total da regra A em até 78 p.p. e reduz a vantagem da regra E, de +1,27 para +0,53 em média.
- **Poucos trades:** sem as dez maiores operações, o lucro da regra B (US$ 32.396) vira prejuízo de US$ 47.009, e o da regra F também some. A regra E ainda ficaria com US$ 44.494, menos da metade do lucro total de US$ 99.375.

### 5. Quais hipóteses merecem acompanhamento e quais seguem inconclusivas?

**Nenhuma regra superou a regra A com robustez.**

- **Acompanhar com dados novos:** a regra E, como hipótese a confirmar e não como estratégia pronta. O desenho deveria diluir a data de início, por exemplo com 11 subcontas que começam em dias seguidos, e ser registrado antes.
- **Inconclusivas:** as regras B e F. A diferença muda de sinal entre os períodos, e o intervalo inclui zero.
- **Sem indício de utilidade:** a regra C, que se comporta como a regra A.
- **Indício contra:** a regra D como foi definida. Seus sinais renderam 0,98 p.p. a menos que os rejeitados nas mesmas datas (IC de −1,75 a −0,20 p.p., sem correção por comparações múltiplas).

## Resultados completos do teste final

![Patrimônio das seis regras no teste final, comparado com a regra A e com o SPY na mesma exposição](figuras/patrimonio_teste_final.png)

![Drawdown das seis regras no teste final](figuras/drawdown_teste_final.png)

| Regra | Retorno total | Volatilidade anual | Sortino | Calmar | Profit factor | Giro anual | Pior sequência de perdas | Maior tempo em drawdown | Soma dos 10 maiores ganhos | Lucro sem esses 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | −13,3% | 22,2% | −0,40 | −0,12 | 0,94 | 22,9× | 17 | 371 pregões | US$ 38.591 | −US$ 53.516 |
| B | 34,7% | 26,3% | 0,45 | 0,27 | 1,09 | 22,8× | 15 | 271 pregões | US$ 79.406 | −US$ 47.009 |
| C | −12,7% | 21,3% | −0,42 | −0,13 | 0,94 | 22,8× | 11 | 312 pregões | US$ 37.396 | −US$ 51.638 |
| D | −26,2% | 12,1% | −1,58 | −0,25 | 0,68 | 15,4× | 9 | 471 pregões | US$ 31.132 | −US$ 63.548 |
| E | 101,7% | 19,7% | 1,53 | 0,90 | 1,39 | 22,9× | 15 | 196 pregões | US$ 54.881 | US$ 44.494 |
| F | 10,4% | 11,3% | −0,11 | 0,24 | 1,07 | 22,7× | 11 | 457 pregões | US$ 17.314 | −US$ 8.725 |

- **Sortino:** como o Sharpe, mas só conta a oscilação para baixo.
- **Calmar:** CAGR dividido pelo drawdown máximo.
- **Profit factor:** soma dos ganhos dividida pela soma das perdas. Abaixo de 1, perdeu dinheiro.
- **Giro anual:** quantas vezes a carteira é trocada por inteiro em um ano.

### Por ano

| Ano | A | B | C | D | E | F | SPY | Caixa |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022 (desde 17/out) | 5,7% | 13,0% | −0,7% | −1,1% | 9,2% | 7,7% | 5,4% | 0,7% |
| 2023 | 2,0% | 32,0% | −7,4% | 11,5% | 31,6% | −3,3% | 26,2% | 4,9% |
| 2024 | 15,5% | 13,9% | 24,1% | −16,5% | 27,9% | 4,5% | 24,9% | 5,3% |
| 2025 | −30,3% | −20,7% | −23,5% | −19,9% | 9,7% | 1,4% | 17,6% | 4,3% |
| 2026 (até 24/dez) | 21,6% | −25,8% | 16,6% | 0,7% | 12,6% | −8,1% | 8,8% | 3,7% |

### Diferenças contra a regra A

![Diferença de Sharpe de cada regra contra a regra A, com intervalo de 95%, no teste final e em 2026](figuras/contrastes.png)

O Sharpe de cada regra, sozinho, também tem intervalo largo. Todos incluem o zero:

| Regra | Sharpe no teste final | IC 95% | Sharpe em 2026 | IC 95% |
| --- | ---: | ---: | ---: | ---: |
| A | −0,30 | −1,34 a 0,72 | 0,67 | −1,80 a 2,78 |
| B | 0,31 | −0,72 a 1,40 | −1,01 | −2,84 a 0,16 |
| C | −0,31 | −1,38 a 0,74 | 0,53 | −2,11 a 2,60 |
| D | −1,10 | −2,32 a 0,02 | 0,03 | −2,42 a 0,62 |
| E | 0,98 | −0,17 a 2,09 | 0,50 | −1,29 a 1,57 |
| F | −0,08 | −1,14 a 0,83 | −0,92 | −3,14 a 0,56 |

### Contra o SPY com a mesma exposição

A referência aplica em SPY o peso em ações que a carteira tinha no fechamento anterior e deixa o resto em caixa. O peso é reajustado a cada fechamento, com custo de 10 pb sobre o que muda. Sem esse custo, a referência da regra A renderia 21,9% ao ano em vez de 18,2%.

| Regra | Exposição média | Retorno total: regra / SPY | Volatilidade: regra / SPY | Drawdown máximo: regra / SPY | Sharpe: regra / SPY | Diferença de Sharpe | IC 95% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 90% | −13,3% / 70,5% | 22,2% / 14,1% | −37,3% / −15,6% | −0,30 / 0,93 | −1,23 | −2,06 a −0,34 |
| B | 89% | 34,7% / 66,1% | 26,3% / 14,0% | −36,1% / −18,3% | 0,31 / 0,88 | −0,57 | −1,49 a 0,38 |
| C | 90% | −12,7% / 68,8% | 21,3% / 13,8% | −33,0% / −16,9% | −0,31 / 0,92 | −1,23 | −2,02 a −0,42 |
| D | 57% | −26,2% / 34,5% | 12,1% / 10,4% | −36,4% / −13,5% | −1,10 / 0,50 | −1,60 | −2,77 a −0,66 |
| E | 89% | 101,7% / 67,2% | 19,7% / 14,9% | −27,4% / −17,9% | 0,98 / 0,84 | +0,13 | −0,62 a 0,81 |
| F | 88% | 10,4% / 60,4% | 11,3% / 13,6% | −13,2% / −17,5% | −0,08 / 0,81 | −0,89 | −1,82 a −0,21 |

### Alfa

Alfa é o retorno que sobra depois de descontar a exposição a quatro fatores conhecidos: mercado, tamanho, valor e *momentum*. Os erros-padrão são HAC (*heteroskedasticity and autocorrelation consistent*), que toleram oscilação variável e dias seguidos parecidos. O alfa da regra E é positivo, mas indistinguível de zero. Os das regras A, C, D e F são negativos.

| Regra | Alfa ao ano | IC 95% | Estatística t | Beta de mercado | R² |
| --- | ---: | ---: | ---: | ---: | ---: |
| SPY | −1,1% | −2,5% a 0,4% | −1,41 | 0,99 | 0,99 |
| A | −21,3% | −39,6% a −3,0% | −2,28 | 0,81 | 0,42 |
| B | −4,0% | −25,7% a 17,8% | −0,36 | 0,81 | 0,36 |
| C | −21,8% | −37,2% a −6,3% | −2,76 | 0,83 | 0,47 |
| D | −16,9% | −28,9% a −4,9% | −2,76 | 0,26 | 0,19 |
| E | +5,2% | −9,5% a 19,9% | 0,69 | 0,84 | 0,54 |
| F | −9,7% | −17,9% a −1,5% | −2,31 | 0,49 | 0,44 |

### Caixa sem remuneração

Se o dinheiro parado não rendesse nada, a regra E teria 24,0% ao ano em vez de 24,6%, e a regra D passaria de −9,1% para −10,9%.

## Custos: o que muda a 50 pb por lado

| Regra | Sharpe a 0 pb | Sharpe a 5 pb | Sharpe a 10 pb | Sharpe a 25 pb | Sharpe a 50 pb | CAGR a 0 pb | CAGR a 10 pb | CAGR a 50 pb | Equilíbrio por operação | Equilíbrio do Sharpe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | −0,09 | −0,20 | −0,30 | −0,61 | −1,12 | 0,1% | −4,4% | −20,3% | 5 pb | nem com custo zero |
| B | 0,49 | 0,40 | 0,31 | 0,05 | −0,38 | 15,1% | 9,8% | −8,5% | 37 pb | 28 pb |
| C | −0,10 | −0,21 | −0,31 | −0,63 | −1,17 | 0,3% | −4,2% | −20,1% | 5 pb | nem com custo zero |
| D | −0,86 | −0,98 | −1,10 | −1,46 | −2,06 | −6,4% | −9,1% | −19,0% | nem com custo zero | nem com custo zero |
| E | 1,21 | 1,09 | 0,98 | 0,63 | 0,06 | 30,3% | 24,6% | 4,0% | 62 pb | 53 pb |
| F | 0,32 | 0,12 | −0,08 | −0,68 | −1,67 | 7,9% | 3,1% | −13,9% | 17 pb | 8 pb |

"Equilíbrio por operação" é o custo por lado que zera o ganho médio por operação. "Equilíbrio do Sharpe" é o que iguala a carteira ao caixa.

**A 50 pb por lado, cerca de 1% por operação de ida e volta:**

- Cinco das seis regras perdem dinheiro. A regra B vai de +9,8% para −8,5% ao ano, e a regra F, de +3,1% para −13,9%.
- A regra E cai de 24,6% para 4,0% ao ano, com Sharpe de 0,06: praticamente o caixa.
- A diferença da regra E contra a regra A quase não muda (+1,18), porque as duas giram igual, mas o p ajustado passa de 0,025 para 0,055.

| Regra | Lucro das operações sem custo | Custos pagos a 10 pb | Parte do lucro bruto consumida | Pontos de CAGR perdidos |
| --- | ---: | ---: | ---: | ---: |
| A | −US$ 1.447 | US$ 15.900 | não havia lucro | 4,5 |
| B | US$ 54.349 | US$ 20.492 | 40% | 5,4 |
| C | −US$ 670 | US$ 14.423 | não havia lucro | 4,5 |
| D | −US$ 25.473 | US$ 8.798 | não havia lucro | 2,7 |
| E | US$ 130.466 | US$ 22.591 | 24% | 5,8 |
| F | US$ 25.529 | US$ 15.524 | 66% | 4,7 |

## Qualidade dos sinais, sem o efeito da carteira

A carteira tem dez vagas e compra 0,8% dos sinais de A (737 de 97.987). O estudo de eventos olha todos: compra na abertura seguinte ao sinal e vende na abertura de *h* pregões depois, já com custos.

![Excesso médio de cada sinal sobre o SPY em 10 pregões](figuras/eventos.png)

**Retorno em 10 pregões, teste final**

| Regra | Sinais | Observados | Censurados | Média líquida | IC 95% | Mediana | Acerto | Percentil 5 | Percentil 95 | MAE média | MFE média | Excesso sobre o SPY | IC 95% do excesso |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 97.987 | 97.182 | 754 | +0,26% | −0,40% a 0,86% | +0,09% | 50,8% | −11,7% | 12,5% | −5,4% | 5,8% | −0,44% | −0,87% a −0,01% |
| B | 12.527 | 12.381 | 109 | +0,27% | −0,60% a 1,05% | +0,04% | 50,4% | −15,3% | 16,2% | −6,8% | 7,7% | −0,50% | −1,07% a 0,08% |
| C | 78.470 | 77.833 | 590 | +0,20% | −0,42% a 0,77% | +0,08% | 50,7% | −11,5% | 12,1% | −5,3% | 5,6% | −0,43% | −0,83% a −0,01% |
| D | 1.868 | 1.831 | 14 | −0,59% | −1,43% a 0,16% | −0,20% | 40,9% | −10,6% | 9,6% | −4,5% | 4,2% | −1,57% | −2,04% a −0,85% |
| E | 25.281 | 24.964 | 302 | +0,39% | −0,29% a 1,01% | +0,15% | 51,3% | −11,5% | 12,5% | −5,2% | 5,7% | −0,37% | −0,73% a −0,01% |
| F | 12.710 | 12.596 | 98 | +0,04% | −0,47% a 0,48% | +0,02% | 50,3% | −7,9% | 8,2% | −3,7% | 3,7% | −0,47% | −0,95% a 0,11% |

- **Censurados:** sinais cujo prazo passaria do fim da amostra. Os poucos que faltam para fechar a conta não tiveram abertura no dia seguinte.
- **MAE e MFE** (*maximum adverse* e *maximum favorable excursion*): o quanto o preço chegou a cair e a subir durante a operação.
- Os intervalos vêm de sorteios de blocos de 20 datas, porque os eventos não são independentes: 67% dos sinais de A repetem uma empresa que já tinha sinalizado nos 10 pregões anteriores.

**Outros prazos: retorno líquido médio e, entre parênteses, excesso sobre o SPY**

| Regra | 1 pregão | 3 pregões | 5 pregões | 10 pregões | 20 pregões |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | −0,21% (−0,26%) | −0,22% (−0,38%) | −0,18% (−0,47%) | +0,26% (−0,44%) | +0,69% (−0,75%) |
| B | −0,28% (−0,36%) | −0,30% (−0,57%) | −0,27% (−0,66%) | +0,27% (−0,50%) | +0,85% (−0,71%) |
| C | −0,22% (−0,26%) | −0,25% (−0,38%) | −0,22% (−0,46%) | +0,20% (−0,43%) | +0,57% (−0,77%) |
| D | +0,20% (−0,16%) | +0,19% (−0,44%) | −0,05% (−0,89%) | −0,59% (−1,57%) | +0,81% (−1,60%) |
| E | −0,19% (−0,24%) | −0,12% (−0,30%) | 0,00% (−0,33%) | +0,39% (−0,37%) | +0,80% (−0,70%) |
| F | −0,24% (−0,29%) | −0,18% (−0,36%) | −0,13% (−0,39%) | +0,04% (−0,47%) | +0,50% (−0,67%) |

### Sinais aceitos contra descartados

**Nas mesmas datas, em 10 pregões**

| Filtro | Período | Datas com os dois grupos | Média dos aceitos | Média dos descartados | Diferença | IC 95% (p.p.) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| B | Teste final | 777 | −0,04% | +0,05% | −0,08 p.p. | −0,53 a 0,41 |
| C | Teste final | 770 | +0,04% | +0,07% | −0,03 p.p. | −0,44 a 0,42 |
| D | Teste final | 479 | −0,79% | +0,19% | −0,98 p.p. | −1,75 a −0,20 |
| F | Teste final | 757 | +0,07% | +0,03% | +0,05 p.p. | −0,36 a 0,46 |
| B | 2026 | 234 | +0,21% | −0,22% | +0,42 p.p. | −0,77 a 1,56 |
| C | 2026 | 234 | −0,08% | −0,11% | +0,03 p.p. | −1,07 a 1,14 |
| D | 2026 | 142 | −0,72% | −0,31% | −0,41 p.p. | −1,78 a 1,22 |
| F | 2026 | 226 | −0,57% | −0,08% | −0,49 p.p. | −1,49 a 0,50 |

Só a regra D mostra diferença no teste final, e ela é negativa.

**Distribuição completa no teste final, em 10 pregões**

| Filtro | Sinais de A | Quantidade | Média | Percentil 5 | Percentil 25 | Mediana | Percentil 75 | Percentil 95 | Acerto |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | aceitos | 12.381 | +0,27% | −15,3% | −4,5% | +0,04% | 4,6% | 16,2% | 50,4% |
| B | descartados | 84.801 | +0,25% | −11,2% | −3,5% | +0,10% | 3,8% | 11,9% | 50,9% |
| C | aceitos | 77.833 | +0,20% | −11,5% | −3,6% | +0,08% | 3,7% | 12,1% | 50,7% |
| C | descartados | 19.349 | +0,48% | −12,4% | −4,0% | +0,19% | 4,7% | 14,0% | 51,2% |
| D | aceitos | 1.831 | −0,59% | −10,6% | −3,1% | −0,20% | 1,1% | 9,6% | 40,9% |
| D | descartados | 95.351 | +0,27% | −11,7% | −3,7% | +0,12% | 3,9% | 12,6% | 51,0% |
| F | aceitos | 12.596 | +0,04% | −7,9% | −2,9% | +0,02% | 2,9% | 8,2% | 50,3% |
| F | descartados | 84.586 | +0,29% | −12,2% | −3,8% | +0,11% | 4,1% | 13,2% | 50,9% |

O filtro de volume escolhe ações mais agitadas: a faixa de resultados se alarga para os dois lados, e a média fica igual. Ele também reduz bastante os rompimentos que voltam a fechar abaixo da resistência em cinco pregões (38%, contra 57% da regra A), mas falhar menos não significou ganhar mais.

### Reteste: os mesmos rompimentos, duas políticas

| Política | Média | IC 95% | Mediana | Percentil 5 | Percentil 95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A: compra em t+1 | +0,25% | −0,41% a 0,86% | +0,07% | −11,8% | 12,6% |
| E: espera o reteste | +0,24% | 0,02% a 0,46% | +0,18% | −6,1% | 6,7% |
| E − A | −0,01% | −0,41% a 0,44% | 0,00% | −9,8% | 9,8% |

| Destino do rompimento | Teste final | 2026 |
| --- | ---: | ---: |
| Reteste válido: vira sinal de E | 25.281 | 8.162 |
| Cancelado: mínima furou a faixa | 24.787 | 9.251 |
| Cancelado: fechou abaixo da resistência | 2.307 | 631 |
| Expirado: cinco pregões sem reteste | 11.200 | 3.410 |
| Confirmado, mas fora do universo naquele dia | 63 | 13 |
| Interrompido pelo fim da amostra | 14 | 121 |
| **Total acompanhado** | 63.652 | 21.588 |
| Compras feitas pela carteira E | 734 | 228 |

### A volatilidade se expande depois da contração?

Não. Cinco pregões depois do sinal, o ATR tinha subido em só 33% dos sinais da regra D, contra 60% dos demais.

Um motivo aparece nas operações. Em 50% das compras da regra D, a empresa deixou de negociar em até seis meses, quase sempre por aquisição. O preço fica colado no valor da oferta: a volatilidade cai porque o negócio está fechado, não porque uma alta se aproxima. Essas compras renderam perto de zero (−0,04%); as outras perderam 1,34% em média.

## Bloco adicional: 2026

De 05/01/2026 a 24/12/2026. Este bloco não serviu para escolher nada e tem menos de um ano: os intervalos são enormes, e nenhuma diferença se distingue de zero depois do ajuste.

| Regra | Operações | Exposição média | CAGR | Sharpe líquido | Δ Sharpe contra A | IC 95% da Δ | p ajustado | Drawdown máximo | Taxa de acerto | Ganho/perda | Expectativa por operação |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A** · Máxima de 20 pregões | 230 | 90% | 22,1% | 0,67 | – | – | – | −34,4% | 52,2% | 1,18 | +1,11% |
| **B** · A + volume | 228 | 89% | −26,4% | −1,01 | −1,69 | −3,82 a 0,00 | 0,43 | −42,2% | 45,2% | 0,93 | −1,14% |
| **C** · A + tendência | 230 | 90% | 17,0% | 0,53 | −0,14 | −0,70 a 0,17 | 1,00 | −38,8% | 51,7% | 1,15 | +0,94% |
| **D** · A + contração do ATR | 162 | 61% | 0,7% | 0,03 | −0,65 | −4,04 a 1,57 | 1,00 | −21,0% | 50,6% | 0,99 | +0,02% |
| **E** · Reteste da resistência | 228 | 89% | 12,9% | 0,50 | −0,18 | −2,00 a 1,36 | 1,00 | −17,4% | 51,8% | 1,11 | +0,54% |
| **F** · A + consolidação | 224 | 87% | −8,3% | −0,92 | −1,60 | −4,50 a 1,03 | 1,00 | −19,3% | 47,3% | 0,93 | −0,36% |

O SPY comprado rendeu 8,8% e o caixa, 3,7%.

| Regra | Retorno total | Volatilidade anual | Sortino | Calmar | Profit factor | Giro anual | Pior sequência de perdas | Maior tempo em drawdown | Soma dos 10 maiores ganhos | Lucro sem esses 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 21,6% | 31,6% | 0,97 | 0,64 | 1,17 | 23,5× | 12 | 143 pregões | US$ 52.969 | −US$ 31.872 |
| B | −25,8% | 29,6% | −1,26 | −0,63 | 0,75 | 23,1× | 9 | 172 pregões | US$ 33.869 | −US$ 60.065 |
| C | 16,6% | 32,0% | 0,77 | 0,44 | 1,13 | 23,5× | 12 | 143 pregões | US$ 54.732 | −US$ 38.620 |
| D | 0,7% | 27,5% | 0,04 | 0,03 | 0,98 | 16,5× | 5 | 137 pregões | US$ 17.913 | −US$ 18.684 |
| E | 12,6% | 21,6% | 0,72 | 0,74 | 1,17 | 23,2× | 6 | 121 pregões | US$ 23.129 | −US$ 11.014 |
| F | −8,1% | 12,6% | −1,28 | −0,43 | 0,82 | 22,9× | 15 | 211 pregões | US$ 13.057 | −US$ 21.620 |

Sem as dez maiores operações, as seis regras teriam prejuízo em 2026. A oscilação da regra D vem quase toda de uma ação, a Sadot Group (SDOT), que chegou a mover a carteira 13% em um dia.

![Patrimônio das seis regras em 2026](figuras/patrimonio_2026.png)

![Drawdown das seis regras em 2026](figuras/drawdown_2026.png)

**Contra o SPY com a mesma exposição, 2026**

| Regra | Exposição média | Retorno total: regra / SPY | Volatilidade: regra / SPY | Drawdown máximo: regra / SPY | Sharpe: regra / SPY | Diferença de Sharpe | IC 95% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 90% | 21,6% / 3,3% | 31,6% / 15,3% | −34,4% / −12,7% | 0,67 / 0,05 | +0,63 | −1,45 a 2,40 |
| B | 89% | −25,8% / 3,5% | 29,6% / 13,7% | −42,2% / −10,1% | −1,01 / 0,05 | −1,07 | −3,27 a 0,70 |
| C | 90% | 16,6% / 3,3% | 32,0% / 15,3% | −38,8% / −12,6% | 0,53 / 0,05 | +0,49 | −1,76 a 2,14 |
| D | 61% | 0,7% / 3,2% | 27,5% / 9,5% | −21,0% / −7,2% | 0,03 / 0,00 | +0,03 | −3,33 a 1,84 |
| E | 89% | 12,6% / −0,4% | 21,6% / 13,9% | −17,4% / −11,8% | 0,50 / −0,23 | +0,73 | −1,33 a 2,22 |
| F | 87% | −8,1% / 2,7% | 12,6% / 13,2% | −19,3% / −9,8% | −0,92 / −0,01 | −0,91 | −4,19 a 1,53 |

**Sinais em 10 pregões, 2026**

| Regra | Sinais | Observados | Censurados | Média líquida | IC 95% | Mediana | Acerto | Percentil 5 | Percentil 95 | MAE média | MFE média | Excesso sobre o SPY | IC 95% do excesso |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 32.961 | 32.215 | 720 | +0,06% | −0,93% a 0,84% | −0,13% | 49,0% | −15,5% | 15,7% | −6,8% | 7,4% | −0,19% | −1,06% a 0,44% |
| B | 4.246 | 4.127 | 103 | 0,00% | −1,28% a 0,98% | −0,36% | 47,5% | −19,1% | 20,0% | −8,2% | 9,6% | −0,24% | −1,34% a 0,46% |
| C | 26.624 | 26.113 | 486 | +0,11% | −0,96% a 0,99% | −0,14% | 48,8% | −15,3% | 15,7% | −6,7% | 7,3% | −0,14% | −1,01% a 0,39% |
| D | 316 | 292 | 11 | −0,61% | −2,11% a 0,39% | −0,01% | 48,6% | −16,7% | 11,2% | −3,9% | 4,9% | −0,73% | −2,82% a 0,74% |
| E | 8.162 | 7.950 | 206 | +0,25% | −0,61% a 0,90% | −0,01% | 49,9% | −14,6% | 15,7% | −6,4% | 7,1% | −0,10% | −1,02% a 0,75% |
| F | 3.086 | 3.013 | 62 | +0,37% | −0,74% a 0,98% | +0,31% | 54,6% | −8,4% | 8,6% | −3,8% | 4,3% | +0,14% | −1,88% a 1,41% |

## Testes secundários

São diagnósticos previstos no protocolo. Nenhum mudou a análise principal.

### Saída com stop

Stop inicial a 2 ATR da entrada, depois elevado pela mínima dos dez pregões anteriores, com saída em no máximo 20 pregões. 1R é o risco inicial da operação: a distância até o stop vezes a quantidade.

| Regra | Operações | CAGR | Sharpe | Δ Sharpe contra A | IC 95% | Drawdown máximo | Acerto | Resultado médio em R | Perdas acima de 1R em gap | Pior operação |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 646 | 6,1% | 0,17 | – | – | −32,8% | 37,2% | +0,03 | 35 (5,4%) | −3,47R |
| B | 626 | 12,8% | 0,43 | +0,27 | −0,54 a 1,11 | −34,8% | 40,1% | +0,10 | 35 (5,6%) | −4,84R |
| C | 632 | 5,3% | 0,12 | −0,04 | −0,48 a 0,45 | −27,3% | 38,0% | +0,07 | 31 (4,9%) | −3,47R |
| D | 433 | −3,4% | −0,51 | −0,67 | −2,02 a 0,67 | −34,2% | 38,8% | −0,06 | 10 (2,3%) | −2,89R |
| E | 650 | 15,4% | 0,59 | +0,43 | −0,40 a 1,27 | −17,7% | 36,6% | +0,09 | 25 (3,8%) | −2,66R |
| F | 614 | 5,1% | 0,09 | −0,08 | −0,95 a 0,76 | −15,2% | 37,0% | +0,06 | 42 (6,8%) | −2,64R |

Com essa saída, a vantagem da regra E sobre a regra A cai de +1,27 para +0,43 e deixa de se distinguir de zero. Todas acertam menos, cerca de 4 em 10, e ganham mais quando acertam. O stop não limita a perda a 1R: entre 2% e 7% das operações abriram abaixo dele (gap) e perderam mais.

### Tamanho pela perda máxima planejada

Aqui o orçamento de risco é a perda planejada até o stop, não o peso da posição. "Ordens limitadas" são as que não puderam usar o orçamento por causa dos tetos de 10% do patrimônio, do caixa livre ou da liquidez.

| Regra | Sharpe · 0,5% | Risco efetivo · 0,5% | Ordens limitadas · 0,5% | Sharpe · 1,0% | Risco efetivo · 1,0% | Ordens limitadas · 1,0% | Sharpe · 1,5% | Risco efetivo · 1,5% | Ordens limitadas · 1,5% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 0,19 | 0,42% | 49% | 0,36 | 0,53% | 89% | 0,32 | 0,55% | 97% |
| B | 0,45 | 0,45% | 32% | 0,52 | 0,63% | 81% | 0,51 | 0,67% | 95% |
| C | 0,06 | 0,41% | 52% | 0,27 | 0,52% | 88% | 0,20 | 0,55% | 97% |
| D | −0,90 | 0,32% | 64% | −0,67 | 0,43% | 87% | −0,48 | 0,48% | 94% |
| E | 0,27 | 0,42% | 54% | 0,49 | 0,52% | 91% | 0,51 | 0,54% | 98% |
| F | 0,09 | 0,37% | 84% | 0,13 | 0,38% | 99% | 0,13 | 0,38% | 99% |

Os tetos mandam mais que o orçamento. A 1,5%, entre 94% e 99% das ordens foram limitadas, e o risco efetivo médio ficou entre 0,4% e 0,7%. Em 38% a 56% das ordens a abertura veio acima do fechamento usado no cálculo, e a quantidade foi reduzida para caber no dinheiro reservado.

### Rompimento intradiário, sem esperar o fechamento

Uma ordem de compra fica um centavo acima da resistência, enviada antes da abertura só para as vagas livres, pelas ações mais negociadas.

| Período | Operações | Exposição | CAGR | Sharpe | Diferença contra a regra A | Drawdown máximo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Teste final | 336 | 41% | 24,8% | 1,39 | +1,69 | −8,9% |
| 2026 | 91 | 36% | 13,6% | 0,60 | −0,08 | −13,1% |

O Sharpe de 1,39 chama a atenção, mas não vem do rompimento. As ordens só vão para as ações mais negociadas do mercado: foram 19 nomes em todo o período, com NVDA, TSLA e META à frente, e eles subiram muito. Comprar esses nomes em qualquer dia rendeu o mesmo que comprar quando o gatilho foi tocado:

| Compra entre as dez mais negociadas do dia | Entradas | Média líquida em 10 pregões | IC 95% | Excesso sobre o SPY |
| --- | ---: | ---: | ---: | ---: |
| Qualquer dia, na abertura | 8.050 | +1,49% | 0,46% a 2,59% | +0,64% |
| Gatilho intradiário tocado | 1.377 | +1,42% | 0,09% a 2,69% | +0,45% |
| A confirmada, abertura seguinte | 750 | +1,27% | −0,21% a 2,70% | +0,36% |

Olhando todos os papéis, e não só os dez maiores, o gatilho intradiário perde do SPY. Quase metade dos rompimentos tocados fecha de volta abaixo do nível, e isso só se sabe no fim do dia:

| Grupo de gatilhos | Sinais | Média líquida em 10 pregões | IC 95% | Excesso sobre o SPY |
| --- | ---: | ---: | ---: | ---: |
| Todos os gatilhos | 191.810 | +0,21% | −0,45% a 0,79% | −0,56% |
| Fechou acima da resistência | 97.987 | +1,48% | 0,83% a 2,08% | +0,58% |
| Voltou e fechou abaixo | 93.823 | −1,12% | −1,77% a −0,59% | −1,76% |
| Abriu acima do gatilho | 45.465 | +0,17% | −0,51% a 0,70% | −0,47% |

### Regimes de mercado

O regime é medido no fechamento anterior ao rompimento. SMA200 (*simple moving average*) é a média móvel simples de 200 pregões do SPY. O VIX é o índice de volatilidade esperada do S&P 500, dividido em três faixas pelos 252 pregões anteriores.

**Rompimentos que voltaram a fechar abaixo da resistência em até cinco pregões, teste final**

| Regime na véspera do rompimento | Pregões | A | B | C | D | E | F |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Todos | 806 | 57% | 38% | 56% | 47% | 53% | 56% |
| SPY acima da SMA200 | 686 | 57% | 39% | 56% | 60% | 54% | 56% |
| SPY abaixo da SMA200 | 120 | 52% | 32% | 53% | 26% | 51% | 55% |
| VIX no tercil baixo | 390 | 57% | 38% | 57% | 58% | 53% | 57% |
| VIX no tercil médio | 200 | 60% | 40% | 58% | 58% | 54% | 57% |
| VIX no tercil alto | 216 | 52% | 36% | 52% | 33% | 52% | 52% |

**Excesso médio sobre o SPY em 10 pregões, teste final**

| Regime na véspera do rompimento | Pregões | A | B | C | D | E | F |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Todos | 806 | −0,44% | −0,50% | −0,43% | −1,57% | −0,37% | −0,47% |
| SPY acima da SMA200 | 686 | −0,43% | −0,45% | −0,41% | −1,42% | −0,38% | −0,47% |
| SPY abaixo da SMA200 | 120 | −0,47% | −0,92% | −0,61% | −1,83% | −0,31% | −0,58% |
| VIX no tercil baixo | 390 | −0,20% | −0,14% | −0,26% | −1,25% | −0,22% | −0,55% |
| VIX no tercil médio | 200 | −0,64% | −0,77% | −0,52% | −1,47% | −0,36% | −0,49% |
| VIX no tercil alto | 216 | −0,79% | −0,91% | −0,76% | −1,87% | −0,72% | −0,25% |

O excesso é negativo em todos os regimes e em todas as regras. São diagnósticos e não viram filtro.

## Checagens que fiz depois de ver os resultados

Elas não estavam no protocolo e não alteram a tabela principal. Servem para saber o quanto confiar nela. Além das duas abaixo, também são posteriores a tabela das dez ações mais negociadas e a contagem de empresas adquiridas na regra D.

**Sorte com a data de início.** Como a carteira compra uma fração mínima dos sinais, o dia em que começa muda quais ela pega. Repeti cada conta começando de 0 a 10 pregões depois e comparei todas na mesma janela de datas.

![Diferença de Sharpe contra a regra A conforme a data de início da carteira](figuras/calendario.png)

| Regra | Δ Sharpe no início registrado | Menor das 11 | Maior das 11 | Média das 11 | 11 contas somadas | IC 95% | p ajustado |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | +0,66 | −0,71 | +0,66 | 0,00 | 0,00 | −0,67 a 0,64 | 1,00 |
| C | −0,01 | −0,43 | +0,16 | −0,04 | −0,04 | −0,32 a 0,23 | 1,00 |
| D | −0,74 | −1,70 | −0,71 | −1,23 | −1,25 | −2,51 a −0,22 | 0,17 |
| E | +1,27 | +0,08 | +1,27 | +0,59 | +0,64 | 0,02 a 1,23 | 0,17 |
| F | +0,11 | −0,82 | +0,58 | −0,34 | −0,37 | −1,27 a 0,49 | 1,00 |

Para a regra E, a diferença vai de +0,08 a +1,27, e a data registrada deu o maior valor. Somando as 11 contas, ela cai para +0,64, com p ajustado de 0,17: positiva, mas não significativa após as cinco comparações.

Retorno total no teste final, conforme a data de início:

| Regra | Início registrado | Menor | Maior | Média | Datas acima do caixa | Datas acima do SPY | Datas com Sharpe acima da regra A |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | −17,6% | −18,6% | 59,0% | 19,2% | 7 de 11 | 0 de 11 | – |
| B | 31,4% | −7,5% | 61,8% | 17,3% | 4 de 11 | 0 de 11 | 7 de 11 |
| C | −16,8% | −23,6% | 51,0% | 16,2% | 6 de 11 | 0 de 11 | 4 de 11 |
| D | −26,3% | −26,3% | −26,3% | −26,3% | 0 de 11 | 0 de 11 | 0 de 11 |
| E | 90,6% | 44,7% | 103,8% | 70,1% | 11 de 11 | 3 de 11 | 11 de 11 |
| F | 3,4% | 0,9% | 20,9% | 5,2% | 1 de 11 | 0 de 11 | 3 de 11 |

No mesmo intervalo, o caixa rendeu 15,9% e o SPY comprado, 83,0%. A regra E superou o caixa e a regra A em todas as datas, e o SPY em 3. Em 2026 ela ficou acima da regra A em só 5 das 11. A regra D não varia porque teve poucos sinais nas duas primeiras semanas. Depois delas, as 11 contas compram as mesmas ações.

**Preço de abertura.** A abertura diária é o primeiro negócio do dia, que nem sempre é um preço executável. Troquei as aberturas usadas nas carteiras pelo preço médio dos cinco primeiros minutos, ponderado por volume. O resultado quase não mudou: o Sharpe da regra E foi de 0,98 para 0,93, e a diferença contra a regra A, de +1,27 para +1,22.

## Dados e execução

- **Fonte de preços:** Massive (antiga Polygon), barras diárias, de 30 minutos e de 1 minuto. São 1.253 pregões, de 29/12/2021 a 24/12/2026, iguais ao calendário da NYSE (a bolsa de Nova York).
- **Universo:** ações ordinárias de empresas dos EUA na NYSE, Nasdaq e NYSE American, reconstruído dia a dia com o cadastro histórico. 3.409 papéis foram elegíveis em algum momento.
- **Só emissores dos EUA:** vale o último relatório periódico entregue à SEC (*Securities and Exchange Commission*, o órgão que fiscaliza o mercado de capitais dos EUA) até aquela data. Quem entrega 10-K e 10-Q é doméstico; quem entrega 20-F ou 40-F é estrangeiro e ficou fora.
- **Empresas que sumiram:** 708 papéis pararam de negociar antes do fim e permanecem até o último dia, inclusive os bancos que quebraram em 2023 (SVB, Signature e First Republic).
- **Volume:** a barra diária do fornecedor traz preços da sessão regular, mas volume do dia inteiro. Retirei o pré e o pós-mercado, em média 2,1% do volume.
- **Abertura:** coincide com a primeira barra regular de 30 minutos em 99,98% dos dias.
- **Desdobramentos:** 1.284 aplicados, sempre na base vigente em cada data, sem usar o futuro. Preços de execução são os da época.
- **Proventos:** dividendos reconhecidos na data ex e pagos na data de pagamento. 58 cisões creditadas pelo valor da empresa filha.
- **Caixa (RF, *risk-free*, taxa livre de risco em dólar):** retorno mensal do T-bill de 1 mês, título curto do Tesouro dos EUA, da biblioteca de Kenneth French, repartido pelos pregões do mês. Meses ainda não publicados usam o T-bill de 4 semanas do FRED, a base de dados do banco central dos EUA.
- **Fim da amostra:** as posições abertas em 31/12/2025 foram vendidas naquele fechamento, com custo. São 49 saídas administrativas, identificadas no CSV.

**O que aconteceu com os sinais no teste final**

| Destino do sinal | A | B | C | D | E | F |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compradas | 737 | 738 | 737 | 498 | 734 | 730 |
| … com tamanho reduzido por falta de caixa | 83 | 98 | 97 | 40 | 104 | 113 |
| … com tamanho reduzido pela liquidez | 2 | 8 | 0 | 3 | 4 | 0 |
| Recusadas por falta de vaga | 96.020 | 11.601 | 76.467 | 1.074 | 24.275 | 11.724 |
| Ignoradas: ação já na carteira | 1.159 | 175 | 1.185 | 282 | 261 | 233 |
| Ignoradas: outra classe da mesma empresa na carteira | 65 | 7 | 74 | 0 | 6 | 22 |
| Canceladas: ação não abriu no dia seguinte | 0 | 2 | 1 | 13 | 0 | 0 |

Os sinais do último pregão da amostra não viram ordem, porque a compra cairia no período seguinte. Por isso as somas ficam um pouco abaixo do total de sinais.

## Auditoria

- **Regras registradas antes:** o arquivo `config/protocolo.yaml` foi para o git no commit `e2da273`, antes de qualquer retorno, e o código recusa um arquivo diferente. O simulador só foi para o git depois da primeira execução (commit `fc2dd15`); nenhuma regra mudou entre um e outro.
- **Exemplos do protocolo:** os testes automáticos cobrem todos os casos pedidos e passaram antes da primeira execução das carteiras. Fechar em 100 não sinaliza, exatamente 2 milhões passam na regra B, mínima de 98 cancela o reteste, split de 2 para 1 é neutro e stop de 95 com abertura a 90 sai a 90.
- **Futuro alterado:** embaralhei todas as barras depois de 28/06/2024. Sinais, ordens e patrimônio até essa data ficaram idênticos nas seis regras.
- **Contabilidade:** refiz o patrimônio diário só com a lista de operações, proventos, juros e custos. A maior diferença foi menor que um centavo.
- **Estatística:** refiz a comparação principal só com os CSVs publicados, com outro código e outra semente de sorteio. As diferenças de Sharpe são as mesmas, e os p ajustados mudam no máximo 0,012.
- **Limites:** nunca houve mais de 10 posições, caixa negativo ou duas posições na mesma empresa.
- **Conferência operação a operação:** cinco de cada regra, sorteadas e refeitas a partir dos arquivos brutos por um código separado. As 30 conferem.

| Regra | Ativo | Rompimento | Compra | Venda | Resistência | Preço de compra | Preço de venda | Resultado | Confere? |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | PFE | 01/12/2022 | 02/12/2022 | 16/12/2022 | 50,13 | 50,56 | 53,01 | US$ 504 | sim |
| A | REGN | 18/08/2023 | 21/08/2023 | 05/09/2023 | 810,50 | 825,00 | 835,39 | US$ 109 | sim |
| A | QCOM | 05/12/2023 | 06/12/2023 | 20/12/2023 | 130,60 | 131,98 | 141,97 | US$ 748 | sim |
| A | OKTA | 04/03/2025 | 05/03/2025 | 19/03/2025 | 100,60 | 108,64 | 113,39 | US$ 409 | sim |
| A | TSLA | 11/09/2025 | 12/09/2025 | 26/09/2025 | 358,44 | 370,94 | 428,30 | US$ 1.491 | sim |
| B | DPZ | 15/06/2023 | 16/06/2023 | 03/07/2023 | 315,84 | 330,36 | 334,71 | US$ 131 | sim |
| B | CRWD | 06/10/2023 | 09/10/2023 | 23/10/2023 | 172,64 | 176,50 | 176,00 | −US$ 64 | sim |
| B | TROW | 11/01/2024 | 12/01/2024 | 29/01/2024 | 109,19 | 110,02 | 109,91 | −US$ 42 | sim |
| B | IP | 19/03/2024 | 20/03/2024 | 04/04/2024 | 37,19 | 39,11 | 39,23 | US$ 18 | sim |
| B | META | 30/01/2025 | 31/01/2025 | 14/02/2025 | 682,58 | 691,00 | 726,14 | US$ 770 | sim |
| C | PG | 01/12/2022 | 02/12/2022 | 16/12/2022 | 149,16 | 148,47 | 150,36 | US$ 111 | sim |
| C | REGN | 18/08/2023 | 21/08/2023 | 05/09/2023 | 810,50 | 825,00 | 835,39 | US$ 97 | sim |
| C | QCOM | 05/12/2023 | 06/12/2023 | 20/12/2023 | 130,60 | 131,98 | 141,97 | US$ 639 | sim |
| C | OKTA | 05/03/2025 | 06/03/2025 | 20/03/2025 | 108,60 | 114,36 | 112,29 | −US$ 129 | sim |
| C | META | 16/09/2025 | 17/09/2025 | 01/10/2025 | 775,81 | 779,99 | 721,49 | −US$ 744 | sim |
| D | GE | 18/04/2023 | 19/04/2023 | 03/05/2023 | 97,87 | 98,58 | 101,88 | US$ 316 | sim |
| D | NUVL | 14/11/2023 | 15/11/2023 | 30/11/2023 | 58,68 | 57,58 | 63,02 | US$ 837 | sim |
| D | XEL | 02/04/2024 | 03/04/2024 | 17/04/2024 | 53,89 | 53,86 | 53,01 | −US$ 191 | sim |
| D | ALPN | 09/05/2024 | 10/05/2024 | 20/05/2024 | 64,72 | 64,94 | 64,97 | −US$ 6 | sim |
| D | MRUS | 09/12/2025 | 10/12/2025 | 24/12/2025 | 96,34 | 96,65 | 96,92 | US$ 6 | sim |
| E | META | 01/12/2022 | 05/12/2022 | 19/12/2022 | 118,74 | 121,75 | 116,83 | −US$ 480 | sim |
| E | TJX | 16/08/2023 | 18/08/2023 | 01/09/2023 | 87,81 | 88,50 | 92,50 | US$ 582 | sim |
| E | PWR | 22/08/2023 | 24/08/2023 | 08/09/2023 | 206,43 | 208,52 | 209,41 | US$ 31 | sim |
| E | META | 27/12/2023 | 29/12/2023 | 16/01/2024 | 357,20 | 358,99 | 373,65 | US$ 571 | sim |
| E | FANG | 25/03/2025 | 27/03/2025 | 10/04/2025 | 161,47 | 162,64 | 129,25 | −US$ 3.448 | sim |
| F | HD | 07/06/2023 | 08/06/2023 | 23/06/2023 | 297,77 | 302,16 | 300,32 | −US$ 87 | sim |
| F | LIN | 06/02/2024 | 07/02/2024 | 22/02/2024 | 410,61 | 419,07 | 441,77 | US$ 557 | sim |
| F | COST | 03/05/2024 | 06/05/2024 | 20/05/2024 | 741,00 | 749,59 | 795,25 | US$ 614 | sim |
| F | AMZN | 30/10/2024 | 31/10/2024 | 14/11/2024 | 191,52 | 190,51 | 214,16 | US$ 1.324 | sim |
| F | BRK.B | 17/01/2025 | 21/01/2025 | 04/02/2025 | 462,96 | 471,00 | 464,94 | −US$ 161 | sim |

## Limitações

- **Período curto e favorável:** o teste começa perto do fundo de outubro de 2022 e pega quase só mercado em alta. Não há crise longa na amostra.
- **Pouco poder estatístico:** o erro-padrão das diferenças de Sharpe vai de 0,23 (regra C) a 0,64 (regra D). Melhorias modestas passariam despercebidas.
- **Execução simplificada:** ordens na abertura com frações de ação, sem impacto além do custo fixo.
- **Resistência sem ajuste por proventos:** os sinais corrigem desdobramentos, como pede o protocolo, mas não a queda do preço na data ex de dividendos e cisões.
- **Fim de negociação:** quem para de negociar recebe o último fechamento. Isso ocorreu em 130 operações das carteiras principais, quase sempre por aquisição, com resultado entre −1,1% e +2,2%.
- **Classificação do fornecedor:** alguns fundos de crédito, parcerias e empresas sem operação própria que entregam 10-K são tratados como ação ordinária e ficaram no universo.
- **Fatores:** a série publicada termina em outubro de 2026, então o alfa de 2026 não cobre novembro e dezembro.

**O que falta para completar o protocolo original:** barras diárias, barras de 30 minutos, cadastro histórico, desdobramentos e dividendos de março de 2009 a 28/12/2021. Com eles, o mesmo código preenche desenvolvimento, validação e o começo de 2022. Nenhum teste secundário ficou pendente no período coberto.

## Arquivos

| Conteúdo | Onde está |
| --- | --- |
| Regras congeladas | `config/protocolo.yaml` |
| Métricas, contrastes, referências e resultados por ano | `resultados/principais/` |
| Operações, com ativo, regra, datas, resistência, indicadores, preços, custos, tamanho e motivo de saída | `resultados/principais/operacoes.csv` |
| Patrimônio diário | `resultados/principais/patrimonio_diario.csv` |
| Ordens enviadas e resumo das recusadas | `resultados/principais/ordens_enviadas.csv` e `ordens_resumo.csv` |
| Todos os sinais e todas as ordens | `resultados/volumosos/`, fora do repositório por conter dados do fornecedor em massa |
| Custos | `resultados/custos/` |
| Estudo de eventos | `resultados/eventos/` |
| Stops, risco, intradiário e regimes | `resultados/secundarios/` |
| Checagens posteriores | `resultados/robustez/` |
| Conferências | `resultados/auditoria/` |
| Registro de qualidade dos dados | `resultados/qualidade/` |
| Versões das dependências | `requirements.txt` |

Para refazer: `./rodar.sh dados`, `./rodar.sh testes` e `./rodar.sh analise`. O `README.md` explica cada etapa.

## Fontes

**Séries:** [Massive](https://massive.com) · [Biblioteca de dados de Kenneth French](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) · [VIX, na CBOE](https://www.cboe.com/tradable_products/vix/vix_historical_data/) · [T-bill de 4 semanas, no FRED](https://fred.stlouisfed.org/series/DTB4WK)

**Eventos corporativos conferidos à mão:**

- Honeywell, cisão e grupamento: [comunicado](https://www.honeywell.com/us/en/press/2026/06/honeywell-board-of-directors-sets-record-date-and-announces-expected-timing-for-spin-off-of-honeywell-aerospace-and-honeywell-reverse-stock-split) e [aviso da Nasdaq](https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-399)
- [MSG Rangers](https://www.financialcontent.com/article/bizwire-2026-10-27-msg-rangers-becomes-new-public-company)
- [S&P Global e Mobility Global](https://press.spglobal.com/2026-07-01-S-P-GLOBAL-INC-COMPLETES-SEPARATION-OF-MOBILITY-GLOBAL-INC)
- [BD e Waters](https://www.barchart.com/story/news/106491/bd-completes-combination-of-biosciences-diagnostic-solutions-business-with-waters-corporation)
- [Lennar e Millrose](https://investors.lennar.com/press-releases/2025/01-10-2025-230022870)
- [Select Medical e Concentra](https://www.sec.gov/Archives/edgar/data/1320414/000110465924120386/tm2428815d1_ex99-1.htm)
- [Apollo Commercial, distribuição de liquidação](https://finviz.com/news/400834/apollo-commercial-real-estate-finance-inc-declares-initial-cash-liquidating-distribution)
- Liberty Media: [comunicado](https://www.sec.gov/Archives/edgar/data/1560385/000110465923082079/tm2320270d4_ex99-1.htm) e [relatório trimestral](https://www.sec.gov/Archives/edgar/data/1560385/000155837023013372/lmca-20230630x10q.htm). A proporção de 0,0428 está na fonte; as de 0,25 e 0,028 foram deduzidas do preço.

---

Estudo com dados históricos, sem recomendação de investimento.
