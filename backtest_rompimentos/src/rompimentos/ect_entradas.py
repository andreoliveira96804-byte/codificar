"""Sinais de compra depois do gap: a regra diária com filtros, as variantes e o canal de Keltner em cinco prazos de gráfico.

Nada aqui olha retorno. Cada sinal só usa candles fechados até a hora em que aparece, e a compra é na abertura do candle
seguinte. Preços na base ajustada para a frente (preço × M, volume ÷ M), como nas regras do protocolo.

Hora dentro do pregão: posição da barra de 5 minutos, de 0 (9:30 de Nova York) a 77 (15:55).
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from numba import njit

from . import ect_barras, ect_depois, keltner
from .ect import Estudo

PRAZOS_MIN = (60, 30, 15, 5)
NB = 78                                                             # barras de 5 minutos num pregão inteiro
REGRAS_DIARIAS = ("rompimento", "rompimento + volume", "rompimento + tendência", "regra pedida", "volume 1,5x", "volume pela mediana", "fechamento forte", "sem esticar", "até 20 pregões",
                  "segurou o gap", "topo do gap", "keltner diário", "keltner diário + filtros")


# ------------------------------------------------------------------ gráfico diário
def keltner_diario(es: Estudo, js: np.ndarray, k: keltner.Canal) -> dict[str, np.ndarray]:
    """O indicador no gráfico diário, só com os pregões em que a ação negociou."""
    p = es.p
    out = {n: np.full((p.T, p.N), np.nan) for n in ("base", "atr")} | {"sinal": np.zeros((p.T, p.N), bool)}
    for j in np.unique(js):
        t = np.flatnonzero(~np.isnan(p.C[:, j]))
        m = p.M[t, j]
        r = keltner.rompimento(p.H[t, j] * m, p.L[t, j] * m, p.C[t, j] * m, k)
        for n in out:
            out[n][t, j] = r[n]
    return out


def volume_pela_mediana(es: Estudo, js: np.ndarray, n: int) -> np.ndarray:
    """Volume do pregão ÷ mediana dos n pregões anteriores."""
    out = np.full_like(es.p.V, np.nan)
    js = np.unique(js)
    v = pd.DataFrame(es.p.V[:, js] / es.p.M[:, js])
    with np.errstate(invalid="ignore", divide="ignore"):
        out[:, js] = (v / v.rolling(n).median().shift(1)).to_numpy()
    return out


def dias(es: Estudo, pl: dict) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """Uma linha por evento e pregão da janela, com cada condição já decidida no fechamento daquele pregão."""
    p, ind, f, v = es.p, es.ind, pl["filtros"], pl["variantes"]
    tol = float(es.cfg["sinais"]["tolerancia_relativa"])
    d = ect_depois.dias(es, pl["janela"]["pregoes"])[["i", "g", "j", "t", "idade", "faixa", "nota", "A", "resistencia", "elegivel"]]
    d["e1"] = es.ev.e1.to_numpy()[d.i]
    g, j, t = (d[c].to_numpy() for c in "gjt")
    kd = keltner_diario(es, es.ev.j.to_numpy(), keltner.Canal(**pl["keltner"]["canal"]))
    Ha, La, Ca = p.H * p.M, p.L * p.M, p.C * p.M
    c = Ca[t, j]
    rompe, topo = d.A.to_numpy() == 1, Ha[g, j]
    with np.errstate(invalid="ignore", divide="ignore"):
        d["vol"], d["vol_mediana"] = ind.RVOL[t, j], volume_pela_mediana(es, es.ev.j.to_numpy(), f["janela_do_volume"])[t, j]
        d["tend"] = (c > ind.SMA50[t, j] * (1 + tol)) & (c > ind.SMA200[t, j] * (1 + tol))
        filtro = d.tend.to_numpy() & (d.vol.to_numpy() >= f["volume_minimo"] * (1 - tol))
        amp = (Ha - La)[t, j]
        forte = np.where(amp > 0, (c - La[t, j]) / amp, np.nan) >= v["fechamento_forte"]["parte_do_dia"]
        perto = c - ind.R20[t, j] <= v["sem_esticar"]["atr_maximo"] * ind.ATR[t - 1, j]
    pior = d.assign(c=c).groupby("i").c.cummin().to_numpy()
    segurou = pior >= La[g, j]                                      # nenhum fechamento abaixo da mínima do dia do gap
    antes = np.where(t - 1 > g, Ca[t - 1, j], Ca[g, j])
    cruzou = (c > topo * (1 + tol)) & ~(antes > topo * (1 + tol))
    tend, volume = d.tend.to_numpy(), lambda col, x: d[col].to_numpy() >= x * (1 - tol)
    regras = {
        "rompimento": rompe, "rompimento + volume": rompe & volume("vol", f["volume_minimo"]), "rompimento + tendência": rompe & tend, "regra pedida": rompe & filtro,
        "volume 1,5x": rompe & tend & volume("vol", v["volume_menor"]["volume_minimo"]), "volume pela mediana": rompe & tend & volume("vol_mediana", f["volume_minimo"]),
        "fechamento forte": rompe & filtro & forte, "sem esticar": rompe & filtro & perto, "até 20 pregões": rompe & filtro & (d.idade.to_numpy() <= v["cedo"]["pregoes"]),
        "segurou o gap": rompe & filtro & segurou, "topo do gap": cruzou & filtro, "keltner diário": kd["sinal"][t, j], "keltner diário + filtros": kd["sinal"][t, j] & filtro}
    assert tuple(regras) == REGRAS_DIARIAS
    for n, x in regras.items():
        d[n] = x
    return d, kd



# ------------------------------------------------------------------ gráficos de 5 a 60 minutos
@njit(cache=True)
def _acumulado(linha: np.ndarray, k: np.ndarray, v: np.ndarray, nl: int) -> np.ndarray:
    """Volume do dia até o fim de cada barra de 5 minutos: pregão × barra."""
    m = np.zeros((nl, NB))
    for i in range(len(k)):
        m[linha[i], k[i]] += v[i]
    for r in range(nl):
        for s in range(1, NB):
            m[r, s] += m[r, s - 1]
    return m


@njit(cache=True)
def _proxima_abaixo(c: np.ndarray, base: np.ndarray) -> np.ndarray:
    """Para cada candle, o primeiro a partir dele que fecha abaixo da linha do meio (-1 se nenhum)."""
    out, prox = np.empty(len(c), np.int64), -1
    for i in range(len(c) - 1, -1, -1):
        if c[i] < base[i]:
            prox = i
        out[i] = prox
    return out


@njit(cache=True)
def _minima_ate_o_fim_do_dia(d: np.ndarray, l: np.ndarray) -> np.ndarray:
    out = l.copy()
    for i in range(len(l) - 2, -1, -1):
        if d[i] == d[i + 1]:
            out[i] = min(l[i], out[i + 1])
    return out


def volume_por_hora(d: np.ndarray, k: np.ndarray, v: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Volume acumulado no dia ÷ média do acumulado até a mesma hora nos n pregões anteriores. Devolve (linha de cada barra, matriz)."""
    ds, linha = np.unique(d, return_inverse=True)
    ac = _acumulado(linha, k, v, len(ds))
    s = np.vstack([np.zeros((1, NB)), np.cumsum(ac, axis=0)])
    r = np.full_like(ac, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[n:] = ac[n:] / ((s[n:-1] - s[:-n - 1]) / n)
    return linha, r


def _sinais_da_acao(args: tuple) -> pd.DataFrame:
    """Todos os candles com sinal dentro das janelas dos eventos de uma ação, em todos os prazos."""
    tk, j, evs, M, R20, S1, S2, O, canal, nv = args
    b, T = pd.read_parquet(ect_barras.PASTA / f"{tk}.parquet"), len(M)
    partes = []
    for a, z in ect_barras.trechos(np.array([e[1] for e in evs]), T):
        s = b[(b.d >= a) & (b.d <= z)]
        if not len(s):
            continue
        d, k = s.d.to_numpy(np.int64), s.k.to_numpy(np.int64)
        m = M[d]
        o, h, l, c = (s[x].to_numpy() * m for x in "ohlc")
        v = s.v.to_numpy() / m
        linha, hora = volume_por_hora(d, k, v, nv)
        baixa = _minima_ate_o_fim_do_dia(d, l)
        dono = np.full(T, -1)                                       # evento cuja janela contém cada pregão
        for i, g, ini, fim in evs:
            dono[ini:fim + 1] = i
        for minutos in PRAZOS_MIN:
            D, A, Z, _, H, L, C, V = keltner.agrupar(d, k, o, h, l, c, v, minutos // 5)
            r = keltner.rompimento(H, L, C, canal)
            with np.errstate(invalid="ignore"):
                tend = (C > S1[D - 1]) & (C > S2[D - 1])
            q, abaixo = keltner.volume_relativo(V, nv), _proxima_abaixo(C, r["base"])
            fontes = [("keltner", r["sinal"])]
            if minutos == 5:                                        # a regra diária conferida a cada 5 minutos, sem esperar o fechamento
                with np.errstate(invalid="ignore"):
                    fontes.append(("antecipada", C > R20[D]))
            for tipo, sinal in fontes:
                x = np.flatnonzero(sinal[:-1] & (dono[D[:-1]] >= 0))
                y = x + 1                                           # candle da compra
                ok = D[y] - D[x] <= 1
                x, y = x[ok], y[ok]
                novo = D[y] > D[x]
                w = abaixo[y]
                tem = (w >= 0) & (w + 1 < len(D))
                u = np.where(tem, w + 1, 0)
                partes.append(pd.DataFrame(dict(
                    tipo=tipo, min=minutos, i=dono[D[x]], j=j, t=D[x], k=k[Z[x]], fecho=C[x], vol=q[x], tend=tend[x], hora=hora[linha[Z[x]], k[Z[x]]],
                    e=D[y], ke=np.where(novo, 0, k[A[y]]), pe=np.where(novo, O[D[y]], o[A[y]] / M[D[y]]), minima_e=baixa[A[y]] / M[D[y]],
                    x_meio=np.where(tem, D[u], -1), kx_meio=np.where(tem, np.where(D[u] > D[w], 0, k[A[u]]), 0),
                    px_meio=np.where(tem, np.where(D[u] > D[w], O[D[u]], o[A[u]] / M[D[u]]), np.nan), fim_barras=d[-1])))
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def intradiarias(es: Estudo, pl: dict, d: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por candle com sinal, já com a compra no candle seguinte e a saída pela linha do meio do mesmo gráfico."""
    p, ind = es.p, es.ind
    jan = d.groupby("i").t.agg(["min", "max"])
    ini = np.maximum(jan["min"].to_numpy(), es.ev.e1.to_numpy()[jan.index])       # só pregões que já abriram com a nota utilizável
    evs = pd.DataFrame(dict(i=jan.index, g=es.ev.g.to_numpy()[jan.index], ini=ini, fim=jan["max"].to_numpy(), tk=es.ev.tk.to_numpy()[jan.index], j=es.ev.j.to_numpy()[jan.index]))
    canal, nv = keltner.Canal(**pl["keltner"]["canal"]), pl["filtros"]["janela_do_volume"]
    tarefas = [(tk, int(j), list(q[["i", "g", "ini", "fim"]].itertuples(index=False, name=None)), p.M[:, j], ind.R20[:, j], ind.SMA50[:, j], ind.SMA200[:, j], p.O[:, j], canal, nv)
               for (tk, j), q in evs.groupby(["tk", "j"])]
    with ProcessPoolExecutor(4) as ex:
        s = pd.concat(ex.map(_sinais_da_acao, tarefas, chunksize=20), ignore_index=True)
    f = pl["filtros"]["volume_minimo"]
    s["filtros"], s["filtros_hora"] = s.tend & (s.vol >= f), s.tend & (s.hora >= f)
    s = s[(s.tipo == "keltner") | s.filtros_hora]
    return s.sort_values(["tipo", "min", "t", "k", "j"], ignore_index=True)
