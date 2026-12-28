"""Indicadores e sinais das regras A–F.

Tudo é calculado na base "ajustada para a frente": preço × M[t] e volume ÷ M[t], onde M[t] é o
produto dos desdobramentos ocorridos até t. Assim um split não cria salto e nada depende do futuro.
Cada janela é somada diretamente (sem média móvel acumulada) e exige todas as barras presentes.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numba import njit, prange

from .painel import Painel
from .protocolo import Bloco

nan = np.nan


@njit(cache=True)
def _janela(x, a, b, modo):
    """x[a..b] inclusive. modo: 0 média, 1 máximo, 2 mínimo. NaN se faltar qualquer barra."""
    if a < 0:
        return nan
    s = 0.0 if modo == 0 else (-np.inf if modo == 1 else np.inf)
    for i in range(a, b + 1):
        v = x[i]
        if np.isnan(v):
            return nan
        if modo == 0:
            s += v
        elif modo == 1:
            s = max(s, v)
        else:
            s = min(s, v)
    return s / (b - a + 1) if modo == 0 else s


@njit(cache=True)
def _atr(H, L, C, n):
    """ATR de Wilder: média simples dos n primeiros TRs, depois (ATR·(n−1)+TR)/n. Falha de barra reinicia."""
    T = len(C)
    atr = np.full(T, nan)
    k, soma, ant = 0, 0.0, nan
    for t in range(1, T):
        if np.isnan(C[t]) or np.isnan(C[t - 1]):
            k, soma, ant = 0, 0.0, nan
            continue
        tr = max(H[t] - L[t], abs(H[t] - C[t - 1]), abs(L[t] - C[t - 1]))
        k += 1
        if k < n:
            soma += tr
        elif k == n:
            ant = (soma + tr) / n
        else:
            ant = (ant * (n - 1) + tr) / n
        atr[t] = ant
    return atr


@njit(cache=True, parallel=True)
def _tudo(H, L, C, V, M, listado, jan, sma1, sma2, natr, jref, jf):
    T, N = C.shape
    R20, RV, S1 = np.full((T, N), nan), np.full((T, N), nan), np.full((T, N), nan)
    S2, AT, RF_ = np.full((T, N), nan), np.full((T, N), nan), np.full((T, N), nan)
    AMP, EFI, ADV = np.full((T, N), nan), np.full((T, N), nan), np.full((T, N), nan)
    NV = np.zeros((T, N), np.int32)
    for j in prange(N):
        m = M[:, j].copy()
        h, l, c, v = H[:, j] * m, L[:, j] * m, C[:, j] * m, V[:, j] / m
        usd = C[:, j] * V[:, j]
        at = _atr(h, l, c, natr)
        AT[:, j] = at
        n = 0
        for t in range(T):
            NV[t, j] = n
            if listado[t, j] and not np.isnan(c[t]):
                n += 1
            R20[t, j] = _janela(h, t - jan, t - 1, 1)
            vm = _janela(v, t - jan, t - 1, 0)
            if vm > 0:
                RV[t, j] = v[t] / vm
            ADV[t, j] = _janela(usd, t - jan, t - 1, 0)
            S1[t, j] = _janela(c, t - sma1 + 1, t, 0)
            S2[t, j] = _janela(c, t - sma2 + 1, t, 0)
            RF_[t, j] = _janela(at, t - jref - 1, t - 2, 0)
            mx, mn = _janela(h, t - jf, t - 1, 1), _janela(l, t - jf, t - 1, 2)
            if mn > 0:
                AMP[t, j] = mx / mn - 1
            if t - jf >= 0 and not np.isnan(_janela(c, t - jf, t - 1, 0)):
                s = 0.0
                for i in range(t - jf + 1, t):
                    s += abs(c[i] - c[i - 1])
                EFI[t, j] = abs(c[t - 1] - c[t - jf]) / s if s > 0 else 0.0
    return R20, RV, S1, S2, AT, RF_, AMP, EFI, ADV, NV


@dataclass
class Indicadores:
    R20: np.ndarray       # resistência, base ajustada
    RVOL: np.ndarray
    SMA50: np.ndarray
    SMA200: np.ndarray
    ATR: np.ndarray       # ATR14, base ajustada
    ATR_ref: np.ndarray   # média de ATR14 em [t-21, t-2]
    AMP: np.ndarray
    EFI: np.ndarray
    ADV: np.ndarray       # volume financeiro médio nominal de [t-20, t-1]
    n_validos: np.ndarray
    elegivel: np.ndarray
    A: np.ndarray
    B: np.ndarray
    C: np.ndarray
    D: np.ndarray
    F: np.ndarray


def passa_volume(rvol, minimo: float, tol: float):
    return rvol >= minimo * (1 - tol)


def passa_contracao(atr_vespera, referencia, fator: float, tol: float):
    return atr_vespera <= fator * referencia * (1 + tol)


def passa_consolidacao(amplitude, eficiencia, amp_max: float, efi_max: float, tol: float):
    return (amplitude <= amp_max + tol) & (eficiencia <= efi_max + tol)


def calcular(p: Painel, cfg: dict) -> Indicadores:
    s, u = cfg["sinais"], cfg["universo"]
    tol = float(s["tolerancia_relativa"])
    R20, RV, S1, S2, AT, AR, AMP, EFI, ADV, NV = _tudo(
        p.H, p.L, p.C, p.V, p.M, p.listado, s["A"]["janela_maxima"], s["C"]["sma_curta"], s["C"]["sma_longa"],
        s["D"]["atr"], s["D"]["janela_referencia"], s["F"]["janela"])
    Cp = np.vstack([np.full((1, p.N), nan), p.C[:-1]])
    ATp = np.vstack([np.full((1, p.N), nan), AT[:-1]])
    Ca = p.C * p.M
    with np.errstate(invalid="ignore"):
        eleg = (p.listado & p.eua & (NV >= u["pregoes_validos_anteriores"]) & (Cp >= u["preco_minimo_t_menos_1"])
                & (ADV >= float(u["volume_financeiro_medio_20"])))
        A = eleg & (Ca > R20 * (1 + tol))
        B = A & passa_volume(RV, s["B"]["rvol_minimo"], tol)
        C = A & (Ca > S1 * (1 + tol)) & (Ca > S2 * (1 + tol))
        D = A & passa_contracao(ATp, AR, s["D"]["fator"], tol)
        F = A & passa_consolidacao(AMP, EFI, s["F"]["amplitude_maxima"], s["F"]["eficiencia_maxima"], tol)
    return Indicadores(R20, RV, S1, S2, AT, AR, AMP, EFI, ADV, NV, eleg, A, B, C, D, F)


RESULTADOS_E = ("comprado", "cancelado_minima", "cancelado_fechamento", "expirado", "confirmado_inelegivel", "sem_atr", "fronteira")


def retestes(p: Painel, ind: Indicadores, cfg: dict, b: Bloco) -> pd.DataFrame:
    """Acompanha cada rompimento de A até confirmar, cancelar ou expirar (regra E). Níveis na base ajustada."""
    e = cfg["sinais"]["E"]
    tol = float(cfg["sinais"]["tolerancia_relativa"])
    L, C = p.L * p.M, p.C * p.M
    linhas = []
    for j in np.flatnonzero(ind.A[b.ini:b.fim + 1].any(0)):
        livre = b.ini
        for t in np.flatnonzero(ind.A[b.ini:b.fim + 1, j]) + b.ini:
            if t < livre:
                continue                                            # reteste anterior ainda pendente
            R, a = ind.R20[t, j], ind.ATR[t - 1, j]
            if np.isnan(a):
                linhas.append((j, t, R, a, "sem_atr", -1))
                continue
            baixo, alto = R - e["faixa_atr"] * a, R + e["faixa_atr"] * a
            res, fim = "expirado", t + e["prazo"]
            for u in range(t + 1, t + e["prazo"] + 1):
                if u > b.fim:
                    res, fim = "fronteira", b.fim
                    break
                l, c = L[u, j], C[u, j]
                if np.isnan(c):
                    continue
                if l < baixo * (1 - tol):
                    res, fim = "cancelado_minima", u
                    break
                if c < R * (1 - tol):
                    res, fim = "cancelado_fechamento", u
                    break
                if l <= alto * (1 + tol):
                    res, fim = ("comprado" if ind.elegivel[u, j] else "confirmado_inelegivel"), u
                    break
            linhas.append((j, t, R, a, res, fim if res != "expirado" else t + e["prazo"]))
            livre = fim + 1
    d = pd.DataFrame(linhas, columns=["j", "t", "R", "a", "resultado", "u"])
    return d.astype(dict(j=int, t=int, R=float, a=float, u=int)).sort_values(["t", "j"], ignore_index=True)


def tabela(p: Painel, ind: Indicadores, cfg: dict, b: Bloco) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Todos os sinais do bloco (uma linha por regra, papel e confirmação) e o acompanhamento de E."""
    ret = retestes(p, ind, cfg, b)
    partes = []
    for r in "ABCDF":
        k, j = np.nonzero(getattr(ind, r)[b.ini:b.fim + 1])
        partes.append(pd.DataFrame(dict(regra=r, j=j, t=k + b.ini, t_rompimento=k + b.ini)))
    c = ret[ret.resultado == "comprado"]
    partes.append(pd.DataFrame(dict(regra="E", j=c.j.to_numpy(), t=c.u.to_numpy(), t_rompimento=c.t.to_numpy())))
    s = pd.concat(partes, ignore_index=True)
    t, j, t0 = s.t.to_numpy(), s.j.to_numpy(), s.t_rompimento.to_numpy()
    m = p.M[t, j]
    s["R"] = ind.R20[t0, j]                       # base ajustada
    s["resistencia"] = s.R / m                    # nominal na base de t
    s["fechamento"] = p.C[t, j]
    s["rvol"], s["adv20"] = ind.RVOL[t, j], ind.ADV[t, j]
    s["sma50"], s["sma200"] = ind.SMA50[t, j] / m, ind.SMA200[t, j] / m
    s["atr_t"] = ind.ATR[t, j] / m
    s["atr_antes"] = ind.ATR[t0 - 1, j] / m
    s["atr_ref"] = ind.ATR_ref[t0, j] / m
    s["amplitude15"], s["eficiencia15"] = ind.AMP[t0, j], ind.EFI[t0, j]
    s["id"], s["ticker"], s["cik"] = p.ids[j], p.tickers[p.tk[t, j]], p.empresas[p.emp[t, j]]
    s["data"], s["data_rompimento"] = p.datas[t], p.datas[t0]
    s["amostra"] = b.nome
    return s.sort_values(["regra", "t", "j"], ignore_index=True), ret
