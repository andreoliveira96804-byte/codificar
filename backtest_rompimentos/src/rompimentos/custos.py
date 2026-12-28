"""Sensibilidade a custos e ao caixa sem remuneração; custo de equilíbrio."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import avaliacao as av
from .contexto import Contexto, csv, montar
from .protocolo import REGRAS


def cenarios(cx: Contexto) -> None:
    linhas, cons = [], []
    for b in cx.blocos:
        cs = {}
        for pb in cx.cfg["custos"]["cenarios_pb_por_lado"]:
            ex = {}
            for r in REGRAS:
                x = cx.simular(b, r, custo=pb / 1e4)
                m = av.metricas_carteira(x.diario, x.operacoes, cx.rf)
                cs[(pb, r)] = m
                ex[r] = cx.excesso(x)
                z = cs[(0, r)]
                linhas.append(dict(amostra=b, regra=r, pb_por_lado=pb, **{k: m[k] for k in ("trades", "retorno_total", "cagr", "sharpe", "drawdown_max", "taxa_acerto", "expectativa",
                                   "fator_lucro", "custos_usd", "patrimonio_final", "exposicao_media", "giro_anual")}, dif_sharpe_contra_A=m["sharpe"] - cs[(pb, "A")]["sharpe"],
                                   cagr_perdido_com_custos=z["cagr"] - m["cagr"], lucro_bruto_usd=z["lucro_liquido"],
                                   parcela_do_lucro_bruto_consumida=1 - m["lucro_liquido"] / z["lucro_liquido"] if z["lucro_liquido"] > 0 else np.nan))
            if pb in (10, 50):
                _, c = av.inferencia_sharpe(pd.DataFrame(ex), cx.cfg)
                cons.append(c.assign(amostra=b, pb_por_lado=pb))
    csv(pd.DataFrame(linhas), "custos/cenarios.csv")
    csv(pd.concat(cons), "custos/contrastes_por_custo.csv")


def equilibrio(cx: Contexto) -> None:
    """Custo por lado que zera o retorno médio por operação e o Sharpe da carteira (bisseção com ressimulação)."""
    linhas = []
    for b in cx.blocos:
        for r in REGRAS:
            def f(c, k):
                x = cx.simular(b, r, custo=c)
                return x.operacoes.ret_liquido.mean() if k == "operacao" else av.sharpe(cx.excesso(x))
            out = dict(amostra=b, regra=r)
            for k in ("operacao", "sharpe"):
                if f(0.0, k) <= 0:
                    out[f"pb_{k}"], out[f"nota_{k}"] = np.nan, "já não cobre com custo zero"
                    continue
                a, z = 0.0, 0.03
                for _ in range(11):
                    m = (a + z) / 2
                    a, z = (m, z) if f(m, k) > 0 else (a, m)
                out[f"pb_{k}"], out[f"nota_{k}"] = (a + z) / 2 * 1e4, ""
            linhas.append(out)
    csv(pd.DataFrame(linhas), "custos/custo_de_equilibrio.csv", 1)


def caixa_sem_juros(cx: Contexto) -> None:
    linhas = []
    for b in cx.blocos:
        sa = None
        for r in REGRAS:
            x = cx.simular(b, r, remunera_caixa=False)
            m = av.metricas_carteira(x.diario, x.operacoes, cx.rf)
            sa = m["sharpe"] if r == "A" else sa
            linhas.append(dict(amostra=b, regra=r, retorno_total=m["retorno_total"], cagr=m["cagr"], sharpe=m["sharpe"], dif_sharpe_contra_A=m["sharpe"] - sa, drawdown_max=m["drawdown_max"]))
    csv(pd.DataFrame(linhas), "custos/caixa_sem_remuneracao.csv")


if __name__ == "__main__":
    cx = montar()
    for etapa in sys.argv[1:]:
        globals()[etapa](cx)
