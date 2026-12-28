"""O preço de abertura é executável? Compara a abertura diária com os primeiros 5 minutos.

Para cada compra e venda na abertura das carteiras principais, baixa as barras de 1 minuto entre 9h30 e 9h45
de Nova York e calcula o VWAP (preço médio ponderado por volume) dos 5 primeiros minutos. Depois ressimula as
mesmas carteiras trocando a abertura por esse preço. É uma checagem de dados: não muda o resultado principal.
"""
from __future__ import annotations

import dataclasses
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import avaliacao as av
from .baixar import _gravar
from .calendario import tabela
from .caminhos import BRUTOS
from .carteira import Mercado, Parametros, simular
from .contexto import Contexto, csv, ler, montar
from .massive import obter
from .protocolo import REGRAS

ARQ = BRUTOS / "abertura_1min.parquet"


def celulas(cx: Contexto) -> pd.DataFrame:
    """Pares papel × pregão em que alguma carteira principal comprou ou vendeu na abertura."""
    partes = []
    for x in ler("carteiras").values():
        o = x.operacoes
        v = o[o.motivo.str.startswith("prazo")]
        partes += [pd.DataFrame(dict(k=o.e, j=o.j)), pd.DataFrame(dict(k=v.k_saida, j=v.j))]
    d = pd.concat(partes).drop_duplicates().sort_values(["k", "j"], ignore_index=True)
    d["ticker"] = cx.p.tickers[cx.p.tk[d.k, d.j]]
    d["data"] = cx.p.datas[d.k]
    return d


def _um(ticker: str, data: str, abre: int) -> dict:
    r = obter(f"/v2/aggs/ticker/{ticker}/range/1/minute/{abre}/{abre + 14 * 60_000}", dict(adjusted="false", sort="asc", limit=5000)).get("results") or []
    b = [x for x in r if abre <= x["t"] < abre + 15 * 60_000]
    cinco = [x for x in b if x["t"] < abre + 5 * 60_000]
    v5 = sum(x["v"] for x in cinco)
    return dict(ticker=ticker, data=data, primeira=b[0]["o"] if b else np.nan, atraso_min=(b[0]["t"] - abre) / 60_000 if b else np.nan,
                vwap5=sum(x.get("vw", x["c"]) * x["v"] for x in cinco) / v5 if v5 > 0 else np.nan, volume5=v5)


def baixar(cx: Contexto) -> None:
    d = celulas(cx)
    velho = pd.read_parquet(ARQ) if ARQ.exists() else pd.DataFrame(columns=["ticker", "data"])
    falta = d.merge(velho[["ticker", "data"]], on=["ticker", "data"], how="left", indicator=True).query("_merge == 'left_only'")
    abre = tabela().set_index("data").abre_ms
    with ThreadPoolExecutor(32) as ex:
        novo = list(ex.map(lambda x: _um(x[0], x[1], int(abre[x[1]])), falta[["ticker", "data"]].itertuples(index=False, name=None)))
    if novo:
        _gravar(pd.concat([velho, pd.DataFrame(novo)], ignore_index=True), ARQ)
    print("pares:", len(d), "baixados agora:", len(novo), flush=True)


def comparar(cx: Contexto) -> None:
    d = celulas(cx).merge(pd.read_parquet(ARQ), on=["ticker", "data"], how="left")
    d["abertura"] = cx.p.O[d.k, d.j]
    d["dif"] = d.vwap5 / d.abertura - 1
    p = dataclasses.replace(cx.p, O=cx.p.O.copy())
    tem = d.vwap5.notna()
    p.O[d.k[tem], d.j[tem]] = d.vwap5[tem]
    m, par = Mercado(p, cx.ind, cx.rf), Parametros.do_protocolo(cx.cfg, registrar_ordens=False)
    orig, lin, cons = ler("carteiras"), [], []
    dif = d.set_index(["k", "j"]).dif
    for b, bl in cx.blocos.items():
        ex = {}
        for r in REGRAS:
            x, a = simular(m, cx.cand[(b, r)], bl, par), orig[(b, r)]
            assert (x.operacoes[["j", "e", "k_saida"]].to_numpy() == a.operacoes[["j", "e", "k_saida"]].to_numpy()).all()
            o = a.operacoes
            v = o[o.motivo.str.startswith("prazo")]
            de, ds = dif.reindex(pd.MultiIndex.from_arrays([o.e, o.j])).to_numpy(), dif.reindex(pd.MultiIndex.from_arrays([v.k_saida, v.j])).to_numpy()
            mo, mn = av.metricas_carteira(a.diario, o, cx.rf), av.metricas_carteira(x.diario, x.operacoes, cx.rf)
            ex[r] = cx.excesso(x)
            lin.append(dict(amostra=b, regra=r, trades=len(o), compra_dif_media=np.nanmean(de), compra_dif_mediana=np.nanmedian(de), venda_dif_media=np.nanmean(ds),
                            venda_dif_mediana=np.nanmedian(ds), dif_abs_media=np.nanmean(np.abs(np.r_[de, ds])), dif_abs_p95=np.nanquantile(np.abs(np.r_[de, ds]), .95),
                            sem_barra=int(np.isnan(np.r_[de, ds]).sum()), expectativa_abertura=mo["expectativa"], expectativa_vwap5=mn["expectativa"], sharpe_abertura=mo["sharpe"],
                            sharpe_vwap5=mn["sharpe"], cagr_abertura=mo["cagr"], cagr_vwap5=mn["cagr"]))
        _, c = av.inferencia_sharpe(pd.DataFrame(ex), cx.cfg)
        cons.append(c.assign(amostra=b))
    csv(pd.DataFrame(lin), "auditoria/abertura_contra_vwap5.csv")
    csv(pd.concat(cons), "auditoria/contrastes_com_vwap5.csv")
    pior = d[d.dif.abs() >= .05].sort_values("dif", key=abs, ascending=False)
    csv(pior[["ticker", "data", "abertura", "vwap5", "dif", "volume5"]], "auditoria/aberturas_distantes_do_vwap5.csv", 4)
    q = d[(d.primeira / d.abertura - 1).abs() > 5e-4]
    print("pares", len(d), "| sem barra:", int((~tem).sum()), "| primeira barra ≠ abertura diária (>0,05%):", len(q), "| |dif| ≥5%:", len(pior), flush=True)


if __name__ == "__main__":
    cx = montar()
    for etapa in sys.argv[1:]:
        globals()[etapa](cx)
