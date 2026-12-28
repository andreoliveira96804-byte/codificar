"""Rompimento de faixa com canal de Keltner, candle a candle, com as contas de ``ta.ema``, ``ta.atr`` e ``ta.highest`` do Pine Script.

No candle atual: EMA do fechamento, ATR de Wilder e banda de cima = EMA + mult × ATR, tudo já com o próprio candle. A máxima
anterior olha só os N candles antes dele. Há sinal de compra quando a máxima do candle passa essa máxima e o fechamento fica
acima da banda. O sinal só é definitivo no fechamento do candle; por isso a compra é na abertura do candle seguinte.

As funções recebem candles que existem: pregão ou intervalo sem negócio não entra na conta, como nos gráficos.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numba import njit


@dataclass(frozen=True)
class Canal:
    ema: int = 20
    atr: int = 20
    mult: float = 2.0
    faixa: int = 20


@njit(cache=True)
def ema(x: np.ndarray, n: int) -> np.ndarray:
    """Começa no primeiro valor, como ``ta.ema``."""
    out, a = np.empty(len(x)), 2.0 / (n + 1)
    for i in range(len(x)):
        out[i] = x[i] if i == 0 else a * x[i] + (1 - a) * out[i - 1]
    return out


@njit(cache=True)
def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> np.ndarray:
    """Média móvel de Wilder da amplitude verdadeira: começa na média simples das n primeiras, como ``ta.atr``."""
    out, s = np.full(len(c), np.nan), 0.0
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if i < n:
            s += tr
            if i == n - 1:
                out[i] = s / n
        else:
            out[i] = (out[i - 1] * (n - 1) + tr) / n
    return out


@njit(cache=True)
def maxima_anterior(h: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(h), np.nan)
    for i in range(n, len(h)):
        out[i] = h[i - n:i].max()
    return out


@njit(cache=True)
def volume_relativo(v: np.ndarray, n: int) -> np.ndarray:
    """Volume do candle dividido pela média dos n candles anteriores."""
    out = np.full(len(v), np.nan)
    for i in range(n, len(v)):
        m = v[i - n:i].mean()
        if m > 0:
            out[i] = v[i] / m
    return out


def rompimento(h: np.ndarray, l: np.ndarray, c: np.ndarray, k: Canal = Canal()) -> dict[str, np.ndarray]:
    base, a, m = ema(c, k.ema), atr(h, l, c, k.atr), maxima_anterior(h, k.faixa)
    cima = base + k.mult * a
    with np.errstate(invalid="ignore"):
        return dict(base=base, atr=a, cima=cima, maxima=m, sinal=(h > m) & (c > cima))


@njit(cache=True)
def agrupar(d: np.ndarray, k: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, n: int):
    """Junta barras de 5 minutos em candles de n barras contados da abertura (n=12: 9:30, 10:30, ..., 15:30).

    Devolve d, posição da primeira e da última barra com negócio de cada candle, o, h, l, c, v.
    """
    N = len(d)
    novo = np.empty(N, np.int64)
    m = -1
    for i in range(N):
        if i == 0 or d[i] != d[i - 1] or k[i] // n != k[i - 1] // n:
            m += 1
        novo[i] = m
    m += 1
    D, A, Z = np.empty(m, np.int64), np.empty(m, np.int64), np.empty(m, np.int64)
    O, H, L, C, V = np.empty(m), np.full(m, -np.inf), np.full(m, np.inf), np.empty(m), np.zeros(m)
    for i in range(N):
        g = novo[i]
        if i == 0 or novo[i - 1] != g:
            D[g], A[g], O[g] = d[i], i, o[i]
        Z[g], C[g] = i, c[i]
        H[g], L[g] = max(H[g], h[i]), min(L[g], l[i])
        V[g] += v[i]
    return D, A, Z, O, H, L, C, V
