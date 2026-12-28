"""Venda pela média móvel exponencial (EMA) do gráfico diário, com stop fixo de proteção. Checagem posterior ao plano.

Fechou abaixo da média: vende na abertura seguinte. O stop vale durante o pregão; abertura abaixo dele vende na abertura.
Quem ainda não saiu no fim dos dados é avaliado no último fechamento, para não deixar de fora justamente as altas longas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .ect_entradas import NB
from .ect_operar import LINHA, PRAZO, STOP, STOP_ABERTURA, STOP_HORA, TERMINAL, Mesa

ABERTA = 9


def medias(p, n: int) -> np.ndarray:
    """EMA do fechamento ajustado por desdobramentos."""
    c = pd.DataFrame(p.C * p.M)
    return c.ewm(span=n, adjust=False, ignore_na=True).mean().where(c.notna()).to_numpy()


def vender(mesa: Mesa, s: pd.DataFrame, stop: float | np.ndarray | None = None, media: np.ndarray | None = None, minimo: int = 0, prazo: int | None = None) -> pd.DataFrame:
    """stop: distância abaixo da compra, uma só ou uma por operação. minimo: pregões antes de a média começar a valer. prazo: venda na abertura desse pregão depois da compra."""
    p, m = mesa.es.p, mesa.es.m
    T, sai = p.T, []
    stops = np.broadcast_to(np.inf if stop is None else stop, len(s))
    for e, j, pe, baixa, q in zip(s.e, s.j, s.pe, s.minima_e, stops):
        nivel, r, vende = pe * (1 - q) * p.M[e, j], None, None
        for z in range(e, T):
            k, a = p.M[z, j], p.O[z, j]
            if z > m.ultima[j]:
                r = (z, 0, m.C_marca[z, j], TERMINAL)
            elif np.isnan(a):
                continue
            elif z > e and vende is not None:
                r = (z, 0, a, vende)
            elif z > e and prazo is not None and z >= e + prazo:
                r = (z, 0, a, PRAZO)
            elif z > e and a * k <= nivel:
                r = (z, 0, a, STOP_ABERTURA)
            elif (baixa if z == e else p.L[z, j]) * k <= nivel:
                r = (z, STOP_HORA, nivel / k, STOP)
            if r:
                break
            if media is not None and z - e + 1 >= minimo and p.C[z, j] * k < media[z, j]:
                vende = LINHA
        sai.append(r or (T - 1, NB, m.C_marca[T - 1, j], ABERTA))
    x, kx, px, mot = (np.array(v) for v in zip(*sai))
    return mesa.medir(s.assign(x=x, kx=kx, px=px, motivo=mot).reset_index(drop=True))
