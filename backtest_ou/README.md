# Backtest: reversão à média com Ornstein-Uhlenbeck + limiar

Teste, em dados reais e recentes, da regra **"Classical mean reversion trading"** dos slides
[Deep Learning Statistical Arbitrage](https://cfe.columbia.edu/sites/cfe.columbia.edu/files/content/slides/MarkusPelger_Slides%20Deep%20Learning%20Statistical%20Arbitrage.pdf)
(Guijarro-Ordonez, Pelger e Zanotti), com os detalhes do [artigo completo](https://arxiv.org/abs/2106.04028).

**Conclusão:** antes dos custos a regra praticamente empata (+0,4% ao ano). Com os custos que os próprios
slides usam, ela perde cerca de 12% ao ano, e todas as 22 configurações testadas também perdem.

![Resultado](resultados/resultado.png)

## A ideia, em quatro passos

1. **Tirar o que é comum.** Boa parte do movimento de uma ação vem do mercado e do setor. A PCA (*Principal Component
   Analysis*, análise de componentes principais) descobre esses K movimentos comuns. O que sobra é o **resíduo**, o
   movimento próprio da ação.
2. **Ver se o resíduo está esticado.** Os últimos 30 resíduos são somados e ajustados a um processo OU
   (Ornstein-Uhlenbeck), que se comporta como um elástico: quanto mais longe da média μ, mais forte o puxão de volta.
3. **Aplicar a regra do slide 11.** Com `s = (x − μ) / (σ / √2κ)`, a distância até a média medida em desvios-padrão:
   - `s > +1,25`: esticou para cima, **vende**;
   - `s < −1,25`: esticou para baixo, **compra**;
   - no meio: fica de fora.
4. **Montar a carteira.** Os sinais viram uma carteira comprada e vendida, sem exposição aos K movimentos comuns, com
   soma das posições igual a 100% do capital e refeita todo dia no fechamento.

## Parâmetros

| Parâmetro | Valor | De onde vem |
|---|---|---|
| Limiar de entrada (`c_thres`) | 1,25 | slide 52, coluna *Chosen* |
| R² mínimo (qualidade do ajuste, de 0 a 1) | 0,25 | slide 52 |
| Janela do sinal | 30 dias | slides 16 e 52 |
| Fatores comuns (K) | 5 na versão principal; 0 a 15 nos testes | slides 18 e 19 |
| Janela da correlação / dos betas | 252 / 60 dias | artigo, seção III.B |
| Ações | valor de mercado > 0,01% do total no mês anterior | slide 16 |
| Custos | 5 pb por giro + 1 pb ao dia sobre o vendido | slide 25 |

`pb` = ponto-base = 0,01%. A versão principal foi fixada antes de ver qualquer resultado.

## Resultados (10/02/2023 a 24/12/2026, 972 pregões)

O **índice de Sharpe** é o retorno dividido pelo risco: 0 é nada, 1 é bom, negativo é prejuízo.

| K | Sharpe nos slides (2002–2016, sem custos) | Sharpe aqui, sem custos | Retorno/ano sem custos | Retorno/ano com custos |
|---:|---:|---:|---:|---:|
| 0 | −0,18 | 0,19 | +1,6% | −12,3% |
| 1 | 0,21 | 0,79 | +3,7% | −9,5% |
| 3 | 0,77 | 0,74 | +2,3% | −10,7% |
| **5 (principal)** | **0,73** | **0,15** | **+0,4%** | **−12,5%** |
| 8 | 0,87 | 0,78 | +1,9% | −11,0% |
| 10 | 0,63 | 1,16 | +2,5% | −10,2% |
| 15 | 0,62 | 1,08 | +2,0% | −10,5% |

- **O sinal existe, mas é fraco.** Sem custos, os valores de K ficam na mesma faixa dos slides. Com menos de 4 anos, a
  margem de erro do Sharpe é de cerca de ±0,9, então as diferenças entre K podem ser acaso.
- **O giro é o problema.** A carteira troca 92% do capital por dia. A 0,05% por troca, são 11,7% ao ano, mais 1,3% de
  aluguel das ações vendidas.
- **Custo menor não resolve.** Com 1 pb por giro, a versão principal ainda perde 3,2% ao ano. A melhor em Sharpe (K = 10)
  só empata se cada giro custar cerca de 0,5 pb, nove vezes menos que nos slides.
- **Outros limiares não resolvem.** As 12 combinações de limiar (1; 1,25; 1,5) e R² (0; 0,25; 0,5; 0,75) perdem depois
  dos custos.
- **Atrasar a execução piora.** Negociar na abertura ou no fechamento seguinte zera o pouco ganho sem custos.

Os retornos são "em excesso": não incluem os juros do caixa (média de 4,7% ao ano no período).

## Limites deste teste

- **Período diferente do estudo.** O plano de dados cobre 5 anos, e o primeiro é gasto no aquecimento. É um teste fora
  da amostra, não uma réplica de 2002–2016.
- **Mais ações.** A regra de 0,01% dá em média 957 ações hoje, contra cerca de 550 no estudo. Com as 550 maiores, a
  conclusão é a mesma (+1,1% sem custos, −11,9% com custos).
- **Só fatores PCA.** Ficaram de fora Fama-French e IPCA (PCA instrumentada, que exige 46 dados contábeis por empresa).
- **O modelo principal dos slides não foi testado.** As redes neurais (CNN + Transformer) têm Sharpe acima de 3 nos
  slides, sem custos. Este teste trata apenas da regra clássica.
- **Sem impacto de mercado:** supõe negociar no preço de fechamento.

## Cuidados com os dados

- Inclui empresas que saíram da bolsa (Activision, Splunk, Hess…). SVB e Signature Bank contam como perda de 100%.
- Preços ajustados por dividendos, desdobramentos e 27 eventos que a API não registra (`cisoes.json`).
- `testes.py` confere, com dados simulados, que não há uso de dados futuros, que ruído puro não dá lucro e que o código
  bate com uma segunda implementação, escrita direto das fórmulas dos slides.

## Como rodar

```bash
pip install -r requirements.txt
MASSIVE_API_KEY=suachave python baixar_dados.py   # ~1 GB, só na primeira vez
python testes.py
python backtest.py
```

Isto é um estudo, não uma recomendação de investimento.
