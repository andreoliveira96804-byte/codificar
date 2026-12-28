#!/usr/bin/env bash
# Refaz o estudo. Uso:
#   ./rodar.sh dados      baixa tudo e monta o painel (precisa de MASSIVE_API_KEY; ~20 min; ~2 GB)
#   ./rodar.sh testes     exemplos determinísticos e testes do simulador
#   ./rodar.sh analise    carteiras, inferência, eventos, custos, secundários, auditoria, gráficos e relatório (~3 min)
#   ./rodar.sh tudo       as três etapas, nessa ordem
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH=src
mkdir -p dados/logs resultados relatorio

m() { local mod=$1; shift; echo "→ $mod $*"; python -m "rompimentos.$mod" "$@" > "dados/logs/${mod}_${*//\//_}.log" 2>&1 || { echo "FALHOU: $mod $*"; tail -n 20 "dados/logs/${mod}_${*//\//_}.log"; return 1; }; }
juntos() { local p; for p in "$@"; do wait "$p"; done; }

dados() {
  m baixar diario
  m baixar referencia
  for t in splits_v1 splits dividendos; do m baixar eventos "$t"; done   # "splits" serve só para a auditoria independente
  m baixar externos
  m emissores
  m painel                                             # 1ª passada: lista os papéis que precisam de barras de 30 minutos
  if [ -s dados/painel/falta_intradiario.csv ]; then m intradiario dados/painel/falta_intradiario.csv; m painel; fi
  m terminais
}

testes() {
  python -m pytest -q tests/test_carteira.py & a=$!
  python -m pytest -q tests/test_eventos.py & b=$!
  python -m pytest -q tests/test_protocolo.py & c=$!
  juntos $a $b $c
}

analise() {
  m principal carteiras
  m principal avaliar & a=$!; m estudo geral regimes & b=$!; m custos cenarios & c=$!
  juntos $a $b $c
  m custos equilibrio caixa_sem_juros & a=$!; m secundarios swing risco & b=$!; m secundarios intradiario & c=$!
  juntos $a $b $c
  m robustez calendario & a=$!; m robustez dez_mais_negociadas alvos_de_aquisicao & b=$!; m qualidade & c=$!
  juntos $a $b $c
  m auditoria cinco_por_regra reconciliar inferencia_refeita & a=$!; m auditoria futuro_perturbado saltos_em_posicao & b=$!; m abertura baixar comparar & c=$!
  juntos $a $b $c
  m graficos
  m relatorio
}

case "${1:-}" in
  dados) dados ;;
  testes) testes ;;
  analise) analise ;;
  tudo) dados; testes; analise ;;
  *) sed -n '2,6p' "$0"; exit 2 ;;
esac
