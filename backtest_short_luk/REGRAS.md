# Short na resistência (Martin Luk): regras fixadas antes do teste

Escritas antes de rodar qualquer resultado. Tudo é calculado com o fechamento da véspera, exceto local, gatilho e stop.

- **Universo:** ações ordinárias e ADRs dos EUA, inclusive deslistadas; volume financeiro médio de 20 dias >= US$ 100 mi; ADR de 20 dias >= 4%.
- **A. Tendência:** fechamento < EMA50 < EMA150; EMA9 < EMA21; EMA21 menor que há 5 pregões.
- **B. Mercado:** QQQ fechou abaixo da própria EMA21.
- **C. Setor e ação fracos:** >= 60% das ações do mesmo setor (SIC de 4 dígitos; 2 dígitos se houver menos de 5 nomes) abaixo da EMA50, e retorno de 63 dias da ação abaixo da mediana do setor.
- **D. Local:** véspera fechou abaixo da EMA21 e a máxima do dia chega a EMA21 - 0,25 ATR, sem passar de EMA21 + 1 ATR.
- **E. Gatilho:** depois do toque, das 9h45 às 15h30, uma vela de 5 min fecha abaixo da mínima da anterior. Entrada na abertura da vela seguinte. Uma entrada por ação por dia.
- **Stop:** máxima do dia até ali; distância entre 0,3% e 3%. Gap acima do stop sai na abertura.
- **Saída principal:** fechamento do 3o pregão (dia da entrada = 1o).
- **Custos:** 0,05% por lado; 0,10% no stop.
- **Risco:** 0,3% da conta, posição <= 35%, exposição total <= 150%.

Comparações: retirar cada filtro; EMA9 e EMA50 no lugar da EMA21; mesmas ações sem exigir resistência;
saídas alternativas; stop até 2%; custo em dobro. Principal medida: média em R líquido, com intervalo
de confiança por reamostragem de semanas. Período fora da amostra das lives: antes de 25/11/2025.
Fora do teste: balanços, AVWAP, gaps abertos, custo e disponibilidade de aluguel.
