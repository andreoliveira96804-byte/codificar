"""Eventos terminais: o que aconteceu com cada papel que deixou de negociar em bolsa.

1. Procura continuidade no mercado de balcão (OTC, over-the-counter). Se houver, as barras OTC
   entram no painel só para marcação e saída: o papel deixa de ser elegível, mas a perda aparece.
2. Sem continuidade no OTC, assume aquisição ou liquidação e usa o último fechamento em bolsa
   como valor recebido, sem custo de venda. É uma aproximação documentada no relatório.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .ajustes import correcoes
from .baixar import _gravar
from .caminhos import BRUTOS
from .massive import obter
from .painel import Painel

ARQ_REF, ARQ_BAR = BRUTOS / "terminais_ref.parquet", BRUTOS / "terminais_otc.parquet"


def finais(p: Painel) -> pd.DataFrame:
    """Última barra de cada papel que termina antes do fim da amostra."""
    tem = p.tk >= 0
    ult = p.T - 1 - np.argmax(tem[::-1], axis=0)
    j = np.flatnonzero(ult < p.T - 1)
    return pd.DataFrame(dict(j=j, id=p.ids[j], d=ult[j], ticker=p.tickers[p.tk[ult[j], j]], cik=p.empresas[p.emp[ult[j], j]],
                             fechamento=p.C[ult[j], j], nome=p.nomes[j]))


def _candidatos(r, datas: np.ndarray, cor: dict) -> list[dict]:
    """Tickers OTC do mesmo papel (mesmo ticker, com Q de falência ou F) logo após a última barra em bolsa."""
    manual = cor["continuacao_otc_manual"].get(r.ticker)
    if manual:
        return [dict(id=r.id, otc=manual, tipo="CS", figi=None, nome=r.nome, via="manual")]
    alvo = datas[min(r.d + 12, len(datas) - 1)]
    out = []
    for s in (r.ticker + "Q", r.ticker, r.ticker + "F"):
        if s in cor["correspondencias_otc_falsas"]:
            continue
        x = obter(f"/v3/reference/tickers/{s}", {"date": alvo}).get("results") or {}
        if x.get("market") == "otc":
            out.append(dict(id=r.id, otc=s, tipo=x.get("type"), figi=x.get("composite_figi"), nome=x.get("name"), via="ticker"))
    return out


def baixar(p: Painel, n: int = 24) -> None:
    f, cor = finais(p), correcoes()
    if not ARQ_REF.exists():
        t0 = time.time()
        with ThreadPoolExecutor(n) as ex:
            linhas = [x for b in ex.map(lambda r: _candidatos(r, p.datas, cor), f.itertuples()) for x in b]
        _gravar(pd.DataFrame(linhas), ARQ_REF)
        print("referência OTC", len(linhas), f"{time.time() - t0:.0f}s", flush=True)
    c = pd.read_parquet(ARQ_REF).merge(f, on="id", suffixes=("_otc", ""))

    def barras(r) -> pd.DataFrame | None:
        ini = p.datas[min(r.d + 1, p.T - 1)]
        q = obter(f"/v2/aggs/ticker/{r.otc}/range/1/day/{ini}/{p.datas[-1]}", {"adjusted": "false", "limit": 50000}).get("results")
        if not q:
            return None
        q = pd.DataFrame(q)
        q["data"] = pd.to_datetime(q.t, unit="ms", utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
        q["id"], q["otc_ticker"] = r.id, r.otc
        return q[["id", "otc_ticker", "data", "o", "h", "l", "c", "v"]].head(60)

    with ThreadPoolExecutor(n) as ex:
        bs = [b for b in ex.map(barras, c.itertuples()) if b is not None]
    _gravar(pd.concat(bs, ignore_index=True), ARQ_BAR)


def aplicar(p: Painel) -> pd.DataFrame:
    """Acrescenta as barras OTC posteriores à saída de bolsa (o papel segue inelegível). Devolve o registro."""
    b = pd.read_parquet(ARQ_BAR)
    di = {s: k for k, s in enumerate(p.datas)}
    b["d"] = b.data.map(di)
    b = b.dropna(subset=["d"]).astype({"d": int})
    linhas = []
    for r in finais(p).itertuples():
        g = b[b.id == r.id]
        if len(g) == 0:
            continue
        g = g.sort_values(["otc_ticker", "d"])
        g = g[(g.otc_ticker == g.sort_values("d").otc_ticker.iloc[0]) & (g.d > r.d)]
        for c in ("o", "h", "l", "c"):
            getattr(p, c.upper())[g.d.to_numpy(), r.j] = g[c].to_numpy(float)
        p.V_dia[g.d.to_numpy(), r.j] = g.v.to_numpy(float)
        linhas.append(dict(j=r.j, id=r.id, ticker=r.ticker, otc=g.otc_ticker.iloc[0], fim_bolsa=p.datas[r.d], inicio_otc=p.datas[g.d.iloc[0]],
                           fechamento_bolsa=r.fechamento, abertura_otc=float(g.o.iloc[0])))
    return pd.DataFrame(linhas)


if __name__ == "__main__":
    from .painel import carregar
    pn = carregar()
    baixar(pn)
    f = finais(pn)
    b = pd.read_parquet(ARQ_BAR)
    print("papéis que terminaram antes do fim:", len(f), "| com barras OTC depois:", b.id.nunique())
