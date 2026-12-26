# Receita, lucro e big winners

Teste estatístico com ações dos Estados Unidos: **quando a receita e o lucro de uma empresa crescem, a ação tem mais
chance de disparar nos 12 meses seguintes?**

*Big winner*, aqui, é a ação que rendeu 100% ou mais em 12 meses, somando dividendos.

## O que o teste encontrou

147.593 observações (uma empresa em um fim de mês), 3.066 empresas, compras de junho de 2019 a novembro de 2025,
resultados medidos até novembro de 2026. "Cresceu" significa pelo menos 25% acima do mesmo trimestre do ano anterior.

| No último balanço publicado | Dobraram | Caíram mais da metade | Ganho sobre a ação média | Margem de erro (95%) |
|---|---:|---:|---:|---:|
| **Receita e lucro cresceram** | **9,3%** | **7,5%** | **+8,2 pontos** | +2,5 a +14,6 |
| Só a receita cresceu | 10,4% | 15,0% | +2,3 pontos | −8,6 a +12,7 |
| Só o lucro cresceu | 5,2% | 4,2% | +0,3 ponto | −2,9 a +3,1 |
| Nenhum dos dois | 5,4% | 6,5% | −0,9 ponto | −2,4 a +0,9 |
| Todas as ações | 6,1% | 6,9% | 0 | |

Em uma frase: **a receita acha os foguetes, o lucro evita os desastres, e os dois juntos bateram a ação média.**

Três avisos que valem tanto quanto a tabela:

1. Mesmo no melhor grupo, cerca de 9 em cada 10 ações **não** dobraram.
2. O ganho veio sobretudo de 2023 a 2025. Na primeira metade do período (até agosto de 2022) foi de 3,4 pontos, o que não
   se separa da sorte. Medindo o crescimento em 12 meses, em vez do trimestre, também deixa de ser conclusivo.
3. Não ficou provado que o critério vence o S&P 500 (índice com as 500 maiores empresas dos EUA).

### Quantas dobraram, e em quanto tempo

O prazo conta a partir de cada compra simulada (uma por mês), nunca do período inteiro. Pregão é um dia de bolsa aberta.

| Prazo | Empresas que dobraram | De cada 100 compras |
|---|---:|---:|
| Em até 60 pregões (cerca de 3 meses) | 645 | 1,1 |
| Em até 90 pregões (pouco mais de 4 meses) | 969 | 2,2 |
| No fim de 12 meses (a regra do estudo) | 1.423 | 6,1 |

Nos dois prazos curtos, basta ter fechado um pregão valendo o dobro. No de 12 meses, a ação precisa valer o dobro no fim.
Os nomes estão em `resultados/dobraram.csv` e a contagem por faixa de crescimento, em `resultados/dobraram_por_faixa.csv`.
Cada empresa aparece no seu melhor mês de compra, escolhido com o final já conhecido: a lista serve para estudar os casos,
não para medir chance.

Isto é um estudo estatístico, não uma recomendação de investimento.

## Como rodar

Precisa de Python 3.11 ou mais novo, 16 GB de memória (o pico medido foi de 6 GB) e 8 GB livres em disco.

```bash
pip install -r requirements.txt
export MASSIVE_API_KEY="..."                          # preços: conta em massive.com
export SEC_USER_AGENT="Seu Nome seu@email.com"        # a SEC exige identificação

python 01_baixar_precos.py --so dolthub --inicio 2018-01-01 --fim 2022-03-31   # preços de 2018 a 2021
python 01_baixar_precos.py                                                     # preços, dividendos e cadastro desde dez/2021
python 01_baixar_precos.py --so cadastro --inicio 2018-12-31 --fim 2021-12-26
python 01_baixar_precos.py --so eventos --inicio 2018-01-01 --fim 2021-12-26
python 02_baixar_balancos.py --inicio 2017q1
python 03_montar_crescimento.py
python 04_montar_retornos.py
python 05_montar_painel.py
python 06_testar.py                                   # grava tudo em resultados/
python -m pytest -q tests                             # 53 testes automáticos
```

Os números deste README usam dados até 24/12/2026. Para repetir exatamente os mesmos, acrescente `--fim 2026-12-24` ao segundo
comando e `--fim 2026q3` ao comando dos balanços. Sem isso, entram os meses mais novos. Se a SEC ainda não publicou o último
trimestre, o passo 2 para com erro 404: use `--fim` com o trimestre anterior.

Para testar outros limites, mude `RECEITA_MIN`, `LUCRO_MIN`, `GANHOU` ou `UNIVERSO` no começo de `06_testar.py` e rode só
esse passo (menos de um minuto). O arquivo `resultados/testador.csv` já traz 864 combinações prontas.

## O que cada arquivo faz

| Arquivo | Função |
|---|---|
| `01_baixar_precos.py` | Preços diários da bolsa inteira, dividendos, desdobramentos e cadastro histórico |
| `02_baixar_balancos.py` | Balanços oficiais entregues à SEC, com a data de entrega |
| `03_montar_crescimento.py` | Crescimento de receita e lucro, balanço por balanço |
| `04_montar_retornos.py` | Retorno total de cada ação, seguindo a empresa quando o ticker muda |
| `eventos_conferidos.csv` | Cisões, fusões e ações canceladas em falência, conferidas uma a uma em documentos da SEC |
| `05_montar_painel.py` | Junta os dois lados: o que se sabia no dia e o que veio nos 12 meses seguintes |
| `06_testar.py` | Todos os testes estatísticos |
| `07_exportar_relatorio.py` | Prepara os dados da página do relatório |
| `resultados/` | Tabelas finais; `resumo.json` tem todos os números; `dobraram.csv` tem os nomes das que dobraram |

## Erros comuns que o estudo evita

- **Olhar o futuro.** Um balanço só entra na conta depois da data em que foi entregue à SEC.
- **Esquecer quem morreu.** Empresas que quebraram ou foram compradas continuam na amostra (viés de sobrevivência).
- **Big winner falso.** Grupamentos de ações, tickers reciclados, dividendos especiais, ações canceladas em falência e
  desdobramentos registrados por engano são tratados e testados.
- **Balanço trocado.** O cadastro às vezes dá à ação o código de outra empresa. Se os nomes não batem, o código é corrigido.
- **Precisão falsa.** Janelas de 12 meses se sobrepõem. As margens de erro sorteiam blocos de 12 meses seguidos, em vez de
  tratar cada mês como informação nova.
- **Um ano dominar tudo.** Cada mês pesa igual. Agosto de 2021 teve 753 ações no critério; novembro de 2019, só 76.

## Limitações

- São 78 meses de compras, o equivalente a uns 6 ou 7 anos independentes, marcados por pandemia, alta de juros e boom de
  IA (inteligência artificial).
- Sem custos de corretagem, impostos nem câmbio.
- Cisões (a empresa separa um pedaço e entrega ações dele aos acionistas) e fusões com troca de ações foram acrescentadas à
  mão, em `eventos_conferidos.csv`. Casos pequenos podem ter escapado, como alguns bônus de subscrição (o direito de comprar
  ações por um preço fixo).
- As compras simuladas são só no último pregão de cada mês. Uma alta que começou e terminou no meio disso pode não aparecer.
- Empresas estrangeiras que entregam o formulário 20-F, como a TSMC, ficaram de fora.
- Crescimento por aquisição conta como crescimento.
- Os cortes seguem o método CAN SLIM, de William O'Neil (receita +25%; lucro de +18% a +25%, conforme a versão), e não uma
  busca pelo melhor resultado. Mesmo assim, o critério combinado foi testado depois de vistas as primeiras tabelas, o que
  pede cautela.

## Glossário

| Termo | Significado |
|---|---|
| SEC | *Securities and Exchange Commission*, o órgão que fiscaliza a bolsa americana, como a CVM (Comissão de Valores Mobiliários) no Brasil |
| CAN SLIM | Método de William O'Neil. São as iniciais de sete exigências: lucro do trimestre (*Current earnings*), lucro anual (*Annual earnings*), novidade (*New*), oferta e procura (*Supply and demand*), liderança (*Leader*), compra por grandes fundos (*Institutional sponsorship*) e direção do mercado (*Market direction*). Aqui só a parte do crescimento é testada |
| 10-Q e 10-K | Balanço trimestral e balanço anual entregues à SEC |
| YoY | *Year over Year*: comparação com o mesmo período do ano anterior |
| TTM | *Trailing Twelve Months*: soma dos últimos 12 meses |
| LPA | Lucro por ação (em inglês EPS, *Earnings Per Share*) |
| REIT | *Real Estate Investment Trust*, fundo imobiliário americano |
| SPAC | *Special Purpose Acquisition Company*, empresa sem operação criada para comprar outra |
| Excesso | Retorno da ação menos o da ação média no mesmo período |
| IC 95% | Intervalo de confiança: a faixa em que o valor verdadeiro deve estar, com 95% de confiança |
| p-valor | Chance de ver uma diferença desse tamanho se não existisse efeito nenhum. Abaixo de 5% é o corte usual |
| Mediana | O valor do meio da fila; não é puxada por poucos casos extremos |
| Volatilidade | O tamanho do sobe e desce do preço |

## Fontes

- Balanços: [SEC Financial Statement Data Sets](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets)
- Preços: [Massive](https://massive.com) e [DoltHub post-no-preference/stocks](https://www.dolthub.com/repositories/post-no-preference/stocks)
- Cortes de crescimento: método CAN SLIM, segundo a [AAII](https://www.aaii.com/journal/article/william-oneil-can-slim-approach-to-selecting-growth-stocks) (receita +25%, lucro +18% a +20%) e a [Wikipedia](https://en.wikipedia.org/wiki/CAN_SLIM) (lucro +25%)
- Pesquisa anterior na mesma direção: [Jegadeesh e Livnat (2006)](https://rpc.cfainstitute.org/research/financial-analysts-journal/2006/post-earnings-announcement-drift-the-role-of-revenue-surprises)
