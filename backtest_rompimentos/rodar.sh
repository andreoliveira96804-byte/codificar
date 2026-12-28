#!/usr/bin/env bash
# Refaz o estudo. Uso:
#   ./rodar.sh dados      baixa tudo e monta o painel (precisa de MASSIVE_API_KEY; ~20 min; ~2 GB)
#   ./rodar.sh testes     exemplos determinísticos e testes do simulador
#   ./rodar.sh analise    carteiras, inferência, eventos, custos, secundários, auditoria, gráficos e relatório (~3 min)
#   ./rodar.sh tudo       as três etapas, nessa ordem
#   ./rodar.sh ect        estudo das notas de teleconferência (precisa das etapas acima e de dados/ect/notas_ect.xlsx; ~6 min)
#   ./rodar.sh operar     só a terceira parte desse estudo: filtros de volume e tendência, variantes e canal de Keltner (~2 min)
#   ./rodar.sh tendencia  rompimentos em ações fortes do mercado inteiro (~1 min)
#   ./rodar.sh balancos  baixa receita e lucro da SEC (~8 min); depois ./rodar.sh crescimento (~1 min)
#   ./rodar.sh lideranca  força relativa contra o setor e o SPY (~2 min)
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
  python -m pytest -q tests/test_carteira.py tests/test_tendencia.py tests/test_crescimento.py tests/test_lideranca.py & a=$!
  python -m pytest -q tests/test_eventos.py & b=$!
  python -m pytest -q tests/test_protocolo.py & c=$!
  python -m pytest -q tests/test_ect.py tests/test_ect_depois.py tests/test_ect_operar.py & d=$!
  juntos $a $b $c $d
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

ect() {
  [ -s dados/ect/notas_ect.xlsx ] || { echo "Falta a planilha com as notas em dados/ect/notas_ect.xlsx"; return 1; }
  m ect baixar
  m ect_analise & a=$!; m ect_depois analise & b=$!    # o dia do gap; os 60 pregões seguintes
  juntos $a $b
  m ect_auditoria planilha refazer & a=$!; m ect_auditoria embaralhar & b=$!; m ect_auditoria baixar horario periodos & c=$!
  juntos $a $b $c
  m ect_depois embaralhar & a=$!; m ect_depois refazer & b=$!
  juntos $a $b
  m ect_carteiras
  operar
}

operar() {                                             # filtros de volume e tendência, variantes, canal de Keltner
  [ -s dados/ect/barras5/SPY.parquet ] || m ect_barras
  m ect_operar_analise & a=$!; m ect_conta & b=$!
  juntos $a $b
  m ect_faixa                                          # checagem posterior: faixa de abertura e stop curto
}

case "${1:-}" in
  dados) dados ;;
  testes) testes ;;
  analise) analise ;;
  tudo) dados; testes; analise ;;
  ect) ect ;;
  operar) operar ;;
  tendencia) m tendencia ;;
  balancos) m balancos ;;
  crescimento) m crescimento ;;
  lideranca) m lideranca setores && m lideranca ;;
  *) sed -n '2,11p' "$0"; exit 2 ;;
esac
