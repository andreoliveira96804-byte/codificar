"""Gera as tabelas do estudo de eventos e dos regimes."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import eventos as ev
from .contexto import Contexto, csv, ler, montar, salvar
from .protocolo import REGRAS


def geral(cx: Contexto) -> None:
    hs, c = cx.cfg["eventos"]["horizontes"], cx.cfg["custos"]["principal_pb_por_lado"] / 1e4
    res, dif, dist, lin, dec, exp, guard = [], [], [], [], [], [], {}
    for b, bl in cx.blocos.items():
        bo = ev.Blocos(bl, cx.cfg)
        e = ev.avaliar(cx.m, cx.sinais[b], bl, hs, c)
        e["sobreposto"] = ev.marcar_sobreposicao(e, cx.p.emp, 10)
        e["falhou_5"] = ev.falha_do_rompimento(cx.m, e, bl)
        guard[b] = e
        res.append(ev.resumir(e, bo, hs).assign(amostra=b))
        d, q = ev.aceitos_contra_descartados(e, {r: getattr(cx.ind, r) for r in "BCDF"}, bo, hs)
        dif.append(d.assign(amostra=b))
        dist.append(q.assign(amostra=b))
        l, g, det = ev.e_contra_a(cx.m, cx.retestes[b], bl, bo, cx.cfg, c)
        lin.append(l.assign(amostra=b))
        dec.append(g.assign(amostra=b))
        guard[b + "_e"] = det
        # diagnóstico de D: a volatilidade se expande depois?
        a = e[(e.regra == "A") & (e.t + 5 <= bl.fim)]
        raz = cx.ind.ATR[a.t + 5, a.j] / cx.ind.ATR[a.t - 1, a.j]
        dd = cx.ind.D[a.t, a.j]
        for nome, k in (("D aceitos", dd), ("D descartados", ~dd)):
            z = raz[k & ~np.isnan(raz)]
            exp.append(dict(amostra=b, grupo=nome, sinais=len(z), razao_media=z.mean(), razao_mediana=np.median(z), parcela_que_expandiu=(z > 1).mean(),
                            parcela_expandiu_25pct=(z > 1.25).mean()))
    csv(pd.concat(res), "eventos/resumo_por_horizonte.csv")
    csv(pd.concat(dif), "eventos/aceitos_contra_descartados_mesma_data.csv")
    csv(pd.concat(dist), "eventos/distribuicao_aceitos_descartados.csv")
    csv(pd.concat(lin), "eventos/e_contra_a_por_rompimento.csv")
    csv(pd.concat(dec), "eventos/e_decomposicao.csv")
    csv(pd.DataFrame(exp), "eventos/atr_depois_do_sinal.csv")
    salvar("eventos", guard)


def regimes(cx: Contexto) -> None:
    c = cx.cfg["custos"]["principal_pb_por_lado"] / 1e4
    v = pd.read_csv(av.EXTERNOS / "VIX_History.csv")
    dv = pd.to_datetime(v.DATE, format="%m/%d/%Y").dt.strftime("%Y-%m-%d").to_numpy()
    tercil = pd.Series(ev.tercis_vix(v.CLOSE.to_numpy(float)), index=dv).reindex(cx.p.datas).to_numpy()
    acima, _ = ev.regimes(cx.m, np.full(cx.p.T, np.nan))
    guard, cart = ler("eventos"), ler("carteiras")
    nomes = {"spy": {1.0: "SPY acima da SMA200", 0.0: "SPY abaixo da SMA200"}, "vix": {0.0: "VIX no tercil baixo", 1.0: "VIX no tercil médio", 2.0: "VIX no tercil alto"}}
    linhas, dias = [], []
    for b, bl in cx.blocos.items():
        e, bo = guard[b], ev.Blocos(bl, cx.cfg)
        for tipo, serie in (("spy", acima), ("vix", tercil)):
            reg = serie[e.t_rompimento]
            for val, rot in nomes[tipo].items():
                for r in REGRAS:
                    g = e[(e.regra == r) & (reg == val)]
                    o = cart[(b, r)].operacoes
                    o = o[serie[o.t_rompimento] == val]
                    ic = bo.media(g.t.to_numpy(), g.ret_10.to_numpy()) if len(g) else (np.nan, np.nan)
                    d = cart[(b, r)].diario
                    k = d.k.to_numpy()[1:]
                    m = serie[k] == val                              # regime conhecido na véspera do dia
                    x = d.ret.to_numpy()[1:][m] - cx.rf[k][m]
                    linhas.append(dict(amostra=b, regime=rot, regra=r, sinais=len(g), ret10_medio=g.ret_10.mean(), ic_inf=ic[0], ic_sup=ic[1], excesso10_spy=g.exc_10.mean(),
                                       acerto10=(g.ret_10.dropna() > 0).mean() if len(g) else np.nan, taxa_de_falha_5=g.falhou_5.mean(), operacoes=len(o),
                                       expectativa_operacoes=o.ret_liquido.mean() if len(o) else np.nan, pregoes=int(m.sum()),
                                       sharpe_nos_dias=av.sharpe(x) if m.sum() > 2 else np.nan))
        for r in REGRAS:
            g = e[e.regra == r]
            linhas.append(dict(amostra=b, regime="Todos", regra=r, sinais=len(g), ret10_medio=g.ret_10.mean(), excesso10_spy=g.exc_10.mean(), taxa_de_falha_5=g.falhou_5.mean(),
                               acerto10=(g.ret_10.dropna() > 0).mean(), operacoes=len(cart[(b, r)].operacoes), expectativa_operacoes=cart[(b, r)].operacoes.ret_liquido.mean()))
        z = np.arange(bl.ini, bl.fim + 1)
        dias.append(dict(amostra=b, **{rot: int((s[z] == val).sum()) for t, s in (("spy", acima), ("vix", tercil)) for val, rot in nomes[t].items()}))
    csv(pd.DataFrame(linhas), "secundarios/regimes.csv")
    csv(pd.DataFrame(dias), "secundarios/regimes_dias.csv")


if __name__ == "__main__":
    cx = montar()
    for etapa in sys.argv[1:]:
        globals()[etapa](cx)
