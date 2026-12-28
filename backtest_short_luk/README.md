# Backtest: short na resistência com as regras de Martin Luk

**Resultado: sem vantagem.** 2.242 operações de 18/08/2022 a 24/12/2026: acerto de 20,1%, média de -0,22 R por operação
(IC 95%: -0,54 a +0,16) e fator de lucro de 0,80. Sem custos: -0,07 R. Conta simulada: -38,5%, queda máxima de 43,1%.

- Regras fixadas antes do teste: `REGRAS.md`. Todas as variações: `resultados.json`.
- `exploracao.py` testa ex-líderes em queda, ideia criada depois do resultado: também negativa.
- `auditoria.py` refez 150 operações com código separado: 149 iguais; na outra, a auditoria contou um pregão a mais.
- De 75 shorts narrados por ele com preço disponível, só 1 cumpre todas as regras. O teste mede as regras, não o trader.

Limites: sem AVWAP, gaps abertos, balanços, reentradas ou aluguel; setor pela classificação SIC atual, e ações sem SIC
(muitas ADRs) ficam fora do filtro de setor.

Rodar (acesso à API da Massive): `python dados.py CACHE`, `python intraday.py CACHE 0 1`, `python motor.py CACHE`.
