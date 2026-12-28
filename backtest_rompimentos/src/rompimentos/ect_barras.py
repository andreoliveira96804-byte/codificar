"""Barras de 5 minutos da sessão regular em volta de cada evento do estudo das notas ECT, e do SPY no período todo.

Cada ação fica num arquivo só, com os trechos de G−25 a G+60 de todos os seus eventos. Preço e volume são os da época, sem
ajuste. Barra sem negócio não existe, como nos gráficos.
"""
from __future__ import annotations

import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import ect
from .baixar import _gravar
from .calendario import tabela
from .massive import paginar

PASTA = ect.PASTA / "barras5"
ANTES, DEPOIS, PASSO = 25, 60, 300_000


def sessao_regular(barras: list[dict], cal: pd.DataFrame) -> pd.DataFrame:
    """d = pregão no calendário; k = posição da barra na sessão (0 começa às 9:30 de Nova York)."""
    b = pd.DataFrame(barras, columns=["t", "o", "h", "l", "c", "v"])
    t, abre = b.t.to_numpy("int64"), cal.abre_ms.to_numpy()
    d = np.searchsorted(abre, t, side="right") - 1
    ok = (d >= 0) & (t < cal.fecha_ms.to_numpy()[np.clip(d, 0, None)])
    b, d, t = b[ok], d[ok], t[ok]
    out = pd.DataFrame(dict(d=d.astype(np.int16), k=((t - abre[d]) // PASSO).astype(np.int16), **{c: b[c].to_numpy(float) for c in "ohlcv"}))
    return out.drop_duplicates(["d", "k"]).sort_values(["d", "k"], ignore_index=True)


def trechos(g: np.ndarray, T: int) -> list[tuple[int, int]]:
    """Une as janelas dos eventos de uma ação que se encostam."""
    out: list[list[int]] = []
    for x in np.sort(g):
        a, b = max(0, int(x) - ANTES), min(T - 1, int(x) + DEPOIS)
        if out and a <= out[-1][1] + 1:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _um(item: tuple[str, list[tuple[int, int]]]) -> int:
    tk, ts = item
    cal = tabela()
    dias = cal.data.to_numpy()
    b = [x for a, z in ts for x in paginar(f"/v2/aggs/ticker/{tk}/range/5/minute/{dias[a]}/{dias[z]}", dict(adjusted="false", sort="asc", limit=50000))]
    s = sessao_regular(b, cal)
    _gravar(s, PASTA / f"{tk}.parquet")
    return len(s)


def _lote(itens: list) -> int:
    with ThreadPoolExecutor(8) as ex:
        return sum(ex.map(_um, itens))


def baixar() -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    x, T = ect.planilha(), len(tabela())
    g = np.searchsorted(tabela().data.to_numpy(str), x.gap_d.to_numpy(str))
    itens = [(tk, trechos(g[k], T)) for tk, k in x.groupby("tk").indices.items()] + [("SPY", [(0, T - 1)])]
    itens = [z for z in itens if not (PASTA / f"{z[0]}.parquet").exists()]
    t0, n = time.time(), 0
    lotes = [itens[a:a + 16] for a in range(0, len(itens), 16)]
    with ProcessPoolExecutor(4) as ex:
        for a, m in enumerate(ex.map(_lote, lotes), 1):
            n += m
            if a % 10 == 0 or a == len(lotes):
                print(f"{min(a * 16, len(itens))}/{len(itens)} ações, {n / 1e6:.1f} milhões de barras, {time.time() - t0:.0f}s", flush=True)
    print("arquivos:", len(list(PASTA.glob("*.parquet"))), "| baixados agora:", len(itens))


if __name__ == "__main__":
    baixar()
