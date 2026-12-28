"""Reconstrói a sessão regular: separa o volume estendido usando barras de 30 minutos.

A barra diária do fornecedor traz preços da sessão regular, mas volume do dia inteiro
(pré-mercado + regular + leilões + pós-mercado). As barras de minuto não carregam o volume
dos leilões oficiais. Por isso:  volume regular = volume diário − volume estendido,
em que o volume estendido soma as barras iniciadas antes da abertura ou a partir do fechamento.
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
import pandas as pd

from .baixar import _gravar
from .calendario import tabela
from .caminhos import BRUTOS
from .massive import paginar

PASTA = BRUTOS / "intradiario"


def agrega(barras: list[dict], cal: pd.DataFrame) -> pd.DataFrame:
    """Resume barras de 30 min por pregão. Barras fora de pregões do calendário são ignoradas."""
    b = pd.DataFrame(barras, columns=["t", "o", "h", "l", "c", "v"])
    t = b["t"].to_numpy("int64")
    ini_dia = cal.abre_ms.to_numpy() - int(5.5 * 3600_000)      # 04:00 de Nova York
    k = np.searchsorted(ini_dia, t, side="right") - 1
    ok = (k >= 0) & (t < ini_dia[np.clip(k, 0, None)] + 16 * 3600_000)
    b, t, k = b[ok], t[ok], k[ok]
    abre, fecha = cal.abre_ms.to_numpy()[k], cal.fecha_ms.to_numpy()[k]
    b = b.assign(k=k, pre=t < abre, pos=t >= fecha, atraso=(t - abre) / 60_000)
    reg = b[~b.pre & ~b.pos].groupby("k").agg(o30=("o", "first"), h30=("h", "max"), l30=("l", "min"),
                                              c30=("c", "last"), v_reg_min=("v", "sum"), atraso_min=("atraso", "first"))
    ext = pd.DataFrame({"v_pre": b[b.pre].groupby("k").v.sum(), "v_pos": b[b.pos].groupby("k").v.sum()})
    out = reg.join(ext, how="outer")
    out[["v_pre", "v_pos", "v_reg_min"]] = out[["v_pre", "v_pos", "v_reg_min"]].fillna(0.0)
    out.insert(0, "data", cal.data.to_numpy()[out.index.to_numpy()])
    return out.reset_index(drop=True)


def baixar_ticker(ticker: str, ini: str, fim: str) -> int:
    destino = PASTA / f"{ticker}.parquet"
    if destino.exists():
        return 0
    barras = list(paginar(f"/v2/aggs/ticker/{ticker}/range/30/minute/{ini}/{fim}",
                          {"adjusted": "false", "sort": "asc", "limit": 50000}))
    _gravar(agrega(barras, tabela()), destino)
    return len(barras)


def _lote(args: tuple[list[tuple[str, str, str]], int]) -> tuple[int, int]:
    itens, threads = args
    with ThreadPoolExecutor(threads) as ex:
        n = list(ex.map(lambda x: baixar_ticker(*x), itens))
    return len(itens), sum(n)


def baixar_lista(itens: list[tuple[str, str, str]], procs: int = 4, threads: int = 10, tam: int = 40) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    itens = [x for x in itens if not (PASTA / f"{x[0]}.parquet").exists()]
    lotes = [(itens[i:i + tam], threads) for i in range(0, len(itens), tam)]
    t0, feito, barras = time.time(), 0, 0
    with ProcessPoolExecutor(procs) as ex:
        for a, b in ex.map(_lote, lotes):
            feito += a
            barras += b
            print(f"intradiario {feito}/{len(itens)} tickers, {barras/1e6:.1f}M barras, {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    lista = pd.read_csv(sys.argv[1], header=None, keep_default_na=False)[0].tolist()
    baixar_lista([(t, "2022-09-01", "2026-12-24") for t in lista])
