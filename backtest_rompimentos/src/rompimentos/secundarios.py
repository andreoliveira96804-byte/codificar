"""Testes secundários do protocolo: saída com stop, orçamento de risco e rompimento intradiário.

São diagnósticos. Nenhum deles muda a análise principal nem serve para escolher regra, saída ou custo.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import eventos as ev
from .carteira import Parametros, Resultado, simular
from .contexto import Contexto, csv, montar
from .protocolo import REGRAS, Bloco

CHAVES = ["trades", "exposicao_media", "retorno_total", "cagr", "vol_anual", "sharpe", "sortino", "calmar", "drawdown_max", "duracao_drawdown", "taxa_acerto", "razao_ganho_perda",
          "expectativa", "mediana", "fator_lucro", "giro_anual", "pior_sequencia", "custos_usd", "patrimonio_final", "administrativas", "terminais"]


def em_r(o: pd.DataFrame) -> pd.DataFrame:
    """Resultado em R: 1R = (preço de entrada − stop inicial) × quantidade."""
    risco = o.qtd_entrada * (o.preco_entrada - o.stop_inicial)
    return o.assign(risco_usd=risco, R_liquido=o.resultado / risco, R_bruto=(o.resultado + o.custos) / risco, risco_efetivo=risco / o.patrimonio_ref,
                    peso=(o.valor_entrada + o.custo_compra) / o.patrimonio_ref)


def _resumo_r(o: pd.DataFrame) -> dict:
    gap = (o.motivo == "stop_na_abertura") & (o.R_bruto < -1 - 1e-9)
    pior = o.loc[o.R_liquido.idxmin()]
    return dict(R_medio=o.R_liquido.mean(), R_mediano=o.R_liquido.median(), R_p5=o.R_liquido.quantile(.05), R_p95=o.R_liquido.quantile(.95),
                perdas_maiores_que_1R_em_gap=int(gap.sum()), parcela_em_gap=gap.mean(), R_medio_nesses_gaps=o.R_bruto[gap].mean() if gap.any() else np.nan,
                pior_R=pior.R_liquido, pior_R_ativo=f"{pior.ticker} {pior.data_entrada}", saida_por_stop=(o.motivo == "stop").mean(),
                saida_stop_na_abertura=(o.motivo == "stop_na_abertura").mean(), saida_por_prazo=o.motivo.str.startswith("prazo").mean(), pregoes_medio=o.pregoes.mean())


def swing(cx: Contexto) -> None:
    lin, cons, ops, dia = [], [], [], []
    for b in cx.blocos:
        ex, fixa = {}, {}
        for r in REGRAS:
            x = cx.simular(b, r, stop=True)
            o = em_r(x.operacoes)
            ex[r], fixa[r] = cx.excesso(x), cx.excesso(cx.simular(b, r))
            m = av.metricas_carteira(x.diario, x.operacoes, cx.rf)
            lin.append(dict(amostra=b, regra=r, **{k: m[k] for k in CHAVES}, dif_sharpe_contra_saida_fixa=m["sharpe"] - av.sharpe(fixa[r]), **_resumo_r(o)))
            ops.append(o.assign(amostra=b, regra=r))
            dia.append(x.diario.assign(amostra=b, regra=r))
        _, c = av.inferencia_sharpe(pd.DataFrame(ex), cx.cfg)
        cons.append(c.drop(columns="p_holm").assign(amostra=b))
    csv(pd.DataFrame(lin), "secundarios/swing_metricas.csv")
    csv(pd.concat(cons), "secundarios/swing_contrastes_contra_A.csv")
    o = pd.concat(ops, ignore_index=True)
    c = ["amostra", "regra", "ticker", "empresa", "data_rompimento", "data_confirmacao", "data_entrada", "data_saida", "resistencia", "preco_entrada", "stop_inicial", "preco_saida",
         "qtd_entrada", "valor_entrada", "custos", "proventos", "resultado", "ret_liquido", "R_liquido", "R_bruto", "motivo"]
    csv(o[c], "secundarios/swing_operacoes.csv", 6)
    csv(pd.concat(dia)[["amostra", "regra", "data", "patrimonio", "caixa", "acoes", "n_posicoes", "ret"]], "secundarios/swing_patrimonio.csv", 6)


def risco(cx: Contexto) -> None:
    lin = []
    for b in cx.blocos:
        for q in cx.cfg["secundarios"]["risco"]["orcamentos"]:
            for r in REGRAS:
                x = cx.simular(b, r, stop=True, risco=q, registrar_ordens=True)
                m, o, od = av.metricas_carteira(x.diario, x.operacoes, cx.rf), em_r(x.operacoes), x.ordens
                env = od[od.situacao.isin(["executada", "cancelada_abertura_inviavel", "cancelada_reserva_insuficiente", "recusada_sem_quantidade", "recusada_sem_caixa", "recusada_sem_liquidez"])]
                exe = od[od.situacao == "executada"]
                lin.append(dict(amostra=b, orcamento=q, regra=r, **{k: m[k] for k in CHAVES}, risco_efetivo_medio=o.risco_efetivo.mean(), risco_efetivo_mediano=o.risco_efetivo.median(),
                                risco_efetivo_max=o.risco_efetivo.max(), peso_medio=o.peso.mean(), ordens_com_vaga=len(env), limitadas=(env.limite != "risco").mean(),
                                limitadas_patrimonio=(env.limite == "patrimonio").mean(), limitadas_caixa=(env.limite == "caixa").mean(), limitadas_liquidez=(env.limite == "liquidez").mean(),
                                sem_quantidade=int((env.situacao != "executada").sum()), reduzidas_na_abertura=float((exe.qtd_executada < exe.qtd_planejada).mean()),
                                R_medio=o.R_liquido.mean()))
    csv(pd.DataFrame(lin), "secundarios/risco.csv")


# ------------------------------------------------------------------ rompimento intradiário (controle de A)
def candidatos_intradiarios(cx: Contexto, b: Bloco) -> dict[int, list]:
    """Todos os elegíveis de cada pregão, com dados até t−1, no ranking do protocolo."""
    ind, out = cx.ind, {}
    for t in range(b.ini + 1, b.fim + 1):
        j = np.flatnonzero(ind.elegivel[t] & ~np.isnan(ind.R20[t]))
        o = np.lexsort((cx.p.ids[j], -ind.ADV[t, j]))
        out[t] = [(int(x), float(ind.ADV[t, x]), np.nan, float(ind.R20[t, x]), t) for x in j[o]]
    return out


def gatilhos(cx: Contexto, b: Bloco) -> pd.DataFrame:
    """Papéis elegíveis cujo gatilho foi tocado na sessão, com o preço de execução da ordem stop."""
    p, ind = cx.p, cx.ind
    sl = slice(b.ini, b.fim + 1)
    k, j = np.nonzero(ind.elegivel[sl] & ~np.isnan(ind.R20[sl]) & ~np.isnan(p.O[sl]))
    t = k + b.ini
    gat = (np.floor(ind.R20[t, j] / p.M[t, j] * 100 + 1e-6) + 1) / 100
    o, h = p.O[t, j], p.H[t, j]
    ok = (o >= gat) | (h >= gat - 1e-9)
    t, j, gat, o = t[ok], j[ok], gat[ok], o[ok]
    return pd.DataFrame(dict(regra="A intradiário", t=t, j=j, t_rompimento=t, R=ind.R20[t, j], gatilho=gat, preco=np.maximum(o, gat), abriu_acima=o >= gat, confirmou=ind.A[t, j]))


def intradiario(cx: Contexto) -> None:
    c, hs = cx.cfg["custos"]["principal_pb_por_lado"] / 1e4, cx.cfg["eventos"]["horizontes"]
    lin, resumo, ops, dia, cons = [], [], [], [], []
    for b, bl in cx.blocos.items():
        par = Parametros.do_protocolo(cx.cfg, intradiario=True)
        x: Resultado = simular(cx.m, candidatos_intradiarios(cx, bl), bl, par)
        a = cx.simular(b, "A")
        m = av.metricas_carteira(x.diario, x.operacoes, cx.rf)
        sit = x.ordens.situacao.value_counts()
        lin.append(dict(amostra=b, variante="A intradiário", **{k: m[k] for k in CHAVES}, dif_sharpe_contra_A=m["sharpe"] - av.sharpe(cx.excesso(a)),
                        ordens_enviadas=int(sit.get("executada", 0) + sit.get("nao_acionada", 0) + sit.get("cancelada_abertura_inviavel", 0)), acionadas=int(sit.get("executada", 0))))
        _, k = av.inferencia_sharpe(pd.DataFrame({"A": cx.excesso(a), "A intradiário": cx.excesso(x)}), cx.cfg)
        cons.append(k.drop(columns="p_holm").assign(amostra=b))
        ops.append(x.operacoes.assign(amostra=b))
        dia.append(x.diario.assign(amostra=b))
        g = gatilhos(cx, bl)
        e = ev.avaliar(cx.m, g, bl, hs, c, preco=g.preco.to_numpy(), e=g.t.to_numpy())
        e["sobreposto"] = ev.marcar_sobreposicao(e, cx.p.emp, 10)
        bo = ev.Blocos(bl, cx.cfg)
        for nome, z in (("todos os gatilhos", e), ("fechou acima da resistência", e[e.confirmou]), ("voltou e fechou abaixo", e[~e.confirmou]), ("abriu acima do gatilho", e[e.abriu_acima])):
            resumo.append(ev.resumir(z, bo, hs).assign(amostra=b, grupo=nome))
    csv(pd.DataFrame(lin), "secundarios/intradiario_metricas.csv")
    csv(pd.concat(cons), "secundarios/intradiario_contraste.csv")
    csv(pd.concat(resumo).drop(columns="regra"), "secundarios/intradiario_eventos.csv")
    o = pd.concat(ops, ignore_index=True)
    csv(o[["amostra", "ticker", "empresa", "data_entrada", "data_saida", "resistencia", "preco_entrada", "preco_saida", "qtd_entrada", "valor_entrada", "custos", "proventos", "resultado",
           "ret_liquido", "motivo"]], "secundarios/intradiario_operacoes.csv", 6)
    csv(pd.concat(dia)[["amostra", "data", "patrimonio", "caixa", "acoes", "n_posicoes", "ret"]], "secundarios/intradiario_patrimonio.csv", 6)


if __name__ == "__main__":
    cx = montar()
    for etapa in sys.argv[1:]:
        globals()[etapa](cx)
