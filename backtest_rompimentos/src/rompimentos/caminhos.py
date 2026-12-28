"""Caminhos do projeto."""
from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DADOS = Path(os.environ.get("ROMPIMENTOS_DADOS", RAIZ / "dados"))
BRUTOS = DADOS / "brutos"
EXTERNOS = DADOS / "externos"
PAINEL = DADOS / "painel"
RESULTADOS = RAIZ / "resultados"
VOLUMOSOS = RESULTADOS / "volumosos"
RELATORIO = RAIZ / "relatorio"
CONFIG = RAIZ / "config" / "protocolo.yaml"
