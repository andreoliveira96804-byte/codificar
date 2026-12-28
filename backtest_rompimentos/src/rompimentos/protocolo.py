"""Leitura do protocolo congelado e recorte das amostras."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import yaml

from .caminhos import CONFIG

REGRAS = ("A", "B", "C", "D", "E", "F")
NOMES = {"A": "Máxima de 20 pregões", "B": "A + volume", "C": "A + tendência", "D": "A + contração do ATR",
         "E": "Reteste da resistência", "F": "A + consolidação"}


def ler() -> dict:
    """Carrega a configuração e recusa arquivo diferente do que foi congelado."""
    b = CONFIG.read_bytes()
    esperado = (CONFIG.parent / "protocolo.sha256").read_text().split()[0]
    atual = hashlib.sha256(b).hexdigest()
    if atual != esperado:
        raise RuntimeError(f"protocolo.yaml difere do registrado (sha256 {atual[:12]} != {esperado[:12]})")
    return yaml.safe_load(b)


@dataclass(frozen=True)
class Bloco:
    nome: str
    ini: int          # primeiro pregão em que pode haver sinal
    fim: int          # último pregão (inclusive)


def blocos(datas: np.ndarray, cfg: dict) -> list[Bloco]:
    """Amostras com cobertura. O início efetivo respeita os 200 pregões anteriores exigidos."""
    out = []
    for nome, a in cfg["amostras"].items():
        if not isinstance(a, dict):
            continue
        i = max(int(np.searchsorted(datas, a["inicio"])), cfg["universo"]["pregoes_validos_anteriores"])
        f = int(np.searchsorted(datas, a["fim"], side="right")) - 1
        if f > i:
            out.append(Bloco(nome, i, f))
    return out
