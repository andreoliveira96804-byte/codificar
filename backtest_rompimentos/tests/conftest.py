"""Painéis sintéticos. Só servem para testes unitários, nunca para resultados."""
import numpy as np
import pandas as pd
import pytest

from rompimentos import protocolo, sinais
from rompimentos.carteira import Mercado, Parametros, candidatos, simular
from rompimentos.painel import Painel
from rompimentos.protocolo import Bloco


def fazer_painel(O, H, L, C, V, splits=(), prov=(), emp=None):
    """Matrizes T×N já nominais. splits: (d, j, razão). prov: (d, j, valor, d_pagto, tipo)."""
    T, N = C.shape
    R = np.ones((T, N))
    for d, j, r in splits:
        R[d, j] = r
    datas = np.array([str(x.date()) for x in pd.bdate_range("2020-01-01", periods=T)])
    ok = ~np.isnan(C)
    emp = np.arange(N) if emp is None else np.asarray(emp)
    pv = pd.DataFrame(list(prov), columns=["d", "j", "valor", "d_pagto", "tipo"])
    spy = pd.DataFrame(dict(O=np.full(T, 400.0), H=400.0, L=400.0, C=400.0, D=0.0))
    return Painel(datas, np.array([f"ID{j:03d}" for j in range(N)]), O, H, L, C, V, np.cumprod(R, axis=0), ok.copy(),
                  np.where(ok, np.arange(N), -1), np.array([f"T{j}" for j in range(N)]), np.broadcast_to(emp, (T, N)).copy(),
                  np.array([f"E{j}" for j in range(N)]), np.array([f"Empresa {j}" for j in range(N)]), pv, spy, V_dia=V, eua=np.ones((T, N), bool))


def constante(T=260, N=1, o=98.0, h=100.0, l=96.0, c=98.0, v=1e6):
    return tuple(np.full((T, N), x) for x in (o, h, l, c, v))


def aleatorio(T=420, N=30, semente=7, com_eventos=True):
    """Passeio aleatório com splits, dividendos, suspensões e deslistagem."""
    g = np.random.default_rng(semente)
    r = g.normal(0.0004, 0.02, (T, N))
    base = 50 * np.exp(np.cumsum(r, axis=0))
    o = base * np.exp(g.normal(0, 0.006, (T, N)))
    h = np.maximum(o, base) * (1 + g.exponential(0.006, (T, N)))
    l = np.minimum(o, base) * (1 - g.exponential(0.006, (T, N)))
    v = np.exp(g.normal(np.log(2e6), 0.5, (T, N)))
    splits, prov = [], []
    if com_eventos:
        for j in range(0, N, 3):
            d = int(g.integers(230, T - 20))
            z = float(g.choice([2.0, 0.1, 3.0]))
            splits.append((d, j, z))
            for x in (o, h, l, base):
                x[d:, j] /= z
            v[d:, j] *= z
        for j in range(1, N, 3):
            d = int(g.integers(210, T - 20))
            prov.append((d, j, 0.8, d + int(g.integers(0, 15)), "dividendo"))
        d = 300
        prov.append((d, 2, 3.0, d, "cisao"))
        for x in (o, h, l, base, v):
            x[330:334, 5] = np.nan            # suspensão
            x[350:, 8] = np.nan               # deslistagem
    return fazer_painel(o, h, l, base, v, splits, prov)


@pytest.fixture(scope="session")
def cfg():
    return protocolo.ler()


def rodar(p, cfg, regra="A", rf=0.0, bloco=None, **kw):
    b = bloco or Bloco("teste", 200, p.T - 1)
    ind = sinais.calcular(p, cfg)
    s, ret = sinais.tabela(p, ind, cfg, b)
    m = Mercado(p, ind, np.full(p.T, rf))
    return simular(m, candidatos(s[s.regra == regra]), b, Parametros.do_protocolo(cfg, **kw)), s, ret
