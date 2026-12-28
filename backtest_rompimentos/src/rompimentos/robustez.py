"""Diagnóstico POSTERIOR ao teste (não estava no protocolo): sorte de calendário.

A carteira tem só 10 vagas e segura cada posição por 10 pregões: compra menos de 1% dos sinais de A, e quais
sinais ela pega depende do dia em que começou. Aqui a mesma carteira começa 0, 1, …, 10 pregões depois.
Nada da análise principal muda.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import avaliacao as av
from .carteira import Parametros, simular
from .contexto import Contexto, csv, montar
from .protocolo import REGRAS, Bloco

FASES = 11


def calendario(cx: Contexto) -> None:
    par = Parametros.do_protocolo(cx.cfg, registrar_ordens=False)
    lin, cons = [], []
    for b, bl in cx.blocos.items():
        k = np.arange(bl.ini + FASES, bl.fim + 1)                       # janela comum às 11 contas
        soma, sh = {}, {}
        for r in REGRAS:
            v = []
            for s in range(FASES):
                x = simular(cx.m, cx.cand[(b, r)], Bloco(b, bl.ini + s, bl.fim), par)
                d = x.diario.set_index("k")
                ret = d.ret.loc[k].to_numpy()
                sh[(r, s)] = av.sharpe(ret - cx.rf[k])
                o = x.operacoes
                lin.append(dict(amostra=b, regra=r, atraso=s, trades=len(o), sharpe=sh[(r, s)], retorno_total=float(np.prod(1 + ret) - 1), drawdown_max=av.queda(ret)[0],
                                expectativa=o.ret_liquido.mean(), dif_sharpe_contra_A=sh[(r, s)] - sh[("A", s)]))
                v.append(d.patrimonio.reindex(range(bl.ini + FASES - 1, bl.fim + 1)).to_numpy())
            t = np.sum(v, axis=0)
            soma[r] = t[1:] / t[:-1] - 1 - cx.rf[k]
        ic, c = av.inferencia_sharpe(pd.DataFrame(soma), cx.cfg)
        cons.append(c.assign(amostra=b, sharpe=ic.sharpe.to_numpy()[1:], sharpe_A=ic.sharpe[0]))
    d = pd.DataFrame(lin)
    csv(d, "robustez/calendario_por_atraso.csv")
    csv(pd.concat(cons), "robustez/calendario_onze_contas_somadas.csv")


def dez_mais_negociadas(cx: Contexto) -> None:
    """A variante intradiária só envia ordens para os papéis de maior volume. O ganho vem do gatilho ou da lista?"""
    from . import eventos as ev
    from .secundarios import gatilhos
    c, lin = cx.cfg["custos"]["principal_pb_por_lado"] / 1e4, []
    for b, bl in cx.blocos.items():
        bo, ind = ev.Blocos(bl, cx.cfg), cx.ind
        t, j = [], []
        for k in range(bl.ini + 1, bl.fim + 1):
            q = np.flatnonzero(ind.elegivel[k] & ~np.isnan(ind.R20[k]) & ~np.isnan(cx.p.O[k]))
            top = q[np.lexsort((cx.p.ids[q], -ind.ADV[k, q]))][:10]
            t += [k] * len(top)
            j += list(top)
        todo = pd.DataFrame(dict(t=t, j=j))
        g = gatilhos(cx, bl).merge(todo, on=["t", "j"])
        sinal = cx.sinais[b]
        s = sinal[sinal.regra == "A"][["t", "j"]].assign(t=lambda d: d.t + 1).merge(todo.assign(t=todo.t + 1), on=["t", "j"])
        s = s[s.t <= bl.fim]
        for nome, d, preco in (("qualquer dia, na abertura", todo, None), ("gatilho intradiário tocado", g, g.preco.to_numpy()), ("A confirmada, abertura seguinte", s, None)):
            e = ev.avaliar(cx.m, d, bl, [10], c, preco=preco if preco is not None else cx.p.O[d.t, d.j], e=d.t.to_numpy())
            x, z = e.ret_10.to_numpy(), e.exc_10.to_numpy()
            ic = bo.media(d.t.to_numpy(), x)
            lin.append(dict(amostra=b, grupo=nome, entradas=len(d), papeis=int(d.j.nunique()), ret10_medio=np.nanmean(x), ic_inf=ic[0], ic_sup=ic[1], taxa_acerto=(x[~np.isnan(x)] > 0).mean(), excesso10_spy=np.nanmean(z)))
    csv(pd.DataFrame(lin), "robustez/dez_mais_negociadas.csv")


def alvos_de_aquisicao(cx: Contexto) -> None:
    """Quantas entradas estavam em papéis que deixaram de negociar em até 126 pregões (quase sempre aquisições)?"""
    from .contexto import ler
    cart, ca, lin = ler("carteiras"), cx.p.C * cx.p.M, []
    for b, bl in cx.blocos.items():
        s = cx.sinais[b]
        for r in REGRAS:
            for nome, d in (("sinais", s[s.regra == r][["t", "j"]].assign(ret=np.nan)), ("operações", cart[(b, r)].operacoes.assign(ret=lambda o: o.ret_liquido)[["t", "j", "ret"]])):
                t, j = d.t.to_numpy(), d.j.to_numpy()
                some = (cx.m.ultima[j] - t <= 126) & (cx.m.ultima[j] < cx.p.T - 1)
                salto = np.array([np.nanmax(ca[max(1, a - 60):a, x] / ca[max(1, a - 60) - 1:a - 1, x] - 1) for a, x in zip(t, j)])
                y = d.ret.to_numpy()
                lin.append(dict(amostra=b, regra=r, base=nome, n=len(d), some_em_126=some.mean(), salto_10pct_nos_60_anteriores=(salto >= .10).mean(), ambos=(some & (salto >= .10)).mean(),
                                ret_medio_some=y[some].mean() if nome == "operações" and some.any() else np.nan, ret_medio_demais=y[~some].mean() if nome == "operações" else np.nan))
    csv(pd.DataFrame(lin), "robustez/alvos_de_aquisicao.csv")


if __name__ == "__main__":
    cx = montar()
    for etapa in sys.argv[1:]:
        globals()[etapa](cx)
