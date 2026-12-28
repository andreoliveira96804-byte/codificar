"""Carteiras principais: simulação, métricas, referências e inferência."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import avaliacao as av
from .contexto import Contexto, csv, ler, montar, salvar
from .protocolo import REGRAS

COLS_OP = ["amostra", "regra", "ticker", "empresa", "id", "cik", "data_rompimento", "data_confirmacao", "data_entrada", "data_saida", "pregoes", "resistencia",
           "fechamento_confirmacao", "rvol", "sma50", "sma200", "atr_antes", "atr_ref", "atr_confirmacao", "amplitude15", "eficiencia15", "adv20",
           "preco_entrada", "qtd_entrada", "valor_entrada", "custo_compra", "preco_saida", "qtd_saida", "valor_saida", "custo_venda", "custo_cisao", "proventos",
           "custos", "resultado", "ret_bruto", "ret_liquido", "motivo", "patrimonio_ref"]


def anotar(cx: Contexto, b: str, r: str, o: pd.DataFrame) -> pd.DataFrame:
    """Junta a cada operação os indicadores do sinal que a originou."""
    s = cx.sinais[b]
    s = s[s.regra == r].rename(columns=dict(fechamento="fechamento_confirmacao", atr_t="atr_confirmacao"))
    c = ["j", "t", "cik", "fechamento_confirmacao", "rvol", "sma50", "sma200", "atr_antes", "atr_ref", "atr_confirmacao", "amplitude15", "eficiencia15"]
    return o.merge(s[c], on=["j", "t"], how="left").assign(amostra=b, regra=r)


def carteiras(cx: Contexto) -> None:
    out = {}
    for b in cx.blocos:
        for r in REGRAS:
            x = cx.simular(b, r, registrar_ordens=True)
            x.operacoes = anotar(cx, b, r, x.operacoes)
            out[(b, r)] = x
            print(b, r, "operações", len(x.operacoes), "ordens", x.ordens.situacao.value_counts().to_dict(), flush=True)
    salvar("carteiras", out)


def avaliar(cx: Contexto) -> None:
    res = ler("carteiras")
    met, ref, alfas, ics, cons, anual, conref, refd = [], [], [], [], [], [], [], []
    for b, bl in cx.blocos.items():
        k = np.arange(bl.ini + 1, bl.fim + 1)
        rf = cx.rf[k]
        r_spy = av.retorno_spy(cx.p.spy)[k]
        spy = av.spy_comprado(cx.p.spy, bl.ini, bl.fim, 0.001)
        f = cx.fatores.iloc[k]
        lags = cx.cfg["avaliacao"]["fatores"]["hac_defasagens"]
        ex = pd.DataFrame({r: cx.excesso(res[(b, r)]) for r in REGRAS})
        ic, co = av.inferencia_sharpe(ex, cx.cfg)
        ics.append(ic.assign(amostra=b))
        cons.append(co.assign(amostra=b))
        ref.append(dict(amostra=b, serie="SPY comprado", **av.metricas_serie(spy, rf), exposicao_media=1.0))
        ref.append(dict(amostra=b, serie="Caixa (RF)", **av.metricas_serie(rf, rf), exposicao_media=0.0))
        alfas.append(dict(amostra=b, regra="SPY", **av.alfa(spy - rf, f, lags)))
        ini = max(bl.ini + 1, 1)
        diarias = {"amostra": b, "data": cx.p.datas[k], "spy_comprado": spy, "caixa_rf": rf}
        for r in REGRAS:
            x = res[(b, r)]
            met.append(dict(amostra=b, regra=r, inicio=cx.p.datas[ini], fim=cx.p.datas[bl.fim], **av.metricas_carteira(x.diario, x.operacoes, cx.rf)))
            w = x.diario.peso_acoes.to_numpy().copy()
            rr = av.referencia_exposicao(w, r_spy, rf, 0.001)
            r0 = av.referencia_exposicao(w, r_spy, rf, 0.0)
            diarias[f"spy_exposicao_{r}"] = rr
            ref.append(dict(amostra=b, serie=f"SPY com a exposição de {r}", **av.metricas_serie(rr, rf), exposicao_media=float(w[1:].mean())))
            ref.append(dict(amostra=b, serie=f"SPY com a exposição de {r}, sem custo", **av.metricas_serie(r0, rf), exposicao_media=float(w[1:].mean())))
            alfas.append(dict(amostra=b, regra=r, **av.alfa(ex[r].to_numpy(), f, lags)))
            for nome, base in (("SPY com a mesma exposição", rr), ("SPY comprado", spy)):
                _, cr = av.inferencia_sharpe(pd.DataFrame({"ref": base - rf, r: ex[r]}), cx.cfg)
                conref.append(dict(amostra=b, regra=r, referencia=nome, **cr.iloc[0][["dif", "ic_inf", "ic_sup", "p"]]))
            ano = np.array([d[:4] for d in cx.p.datas[k]])
            for a in np.unique(ano):
                g = ano == a
                o = x.operacoes
                oa = o[[d[:4] == a for d in o.data_saida]]
                ms, mr = av.metricas_serie(x.diario.ret.to_numpy()[1:][g], rf[g]), av.metricas_serie(rr[g], rf[g])
                anual.append(dict(amostra=b, ano=a, regra=r, pregoes=int(g.sum()), retorno=ms["retorno_total"], sharpe=ms["sharpe"], drawdown_max=ms["drawdown_max"],
                                  operacoes=len(oa), taxa_acerto=(oa.ret_liquido > 0).mean() if len(oa) else np.nan, expectativa=oa.ret_liquido.mean() if len(oa) else np.nan,
                                  retorno_spy=float(np.prod(1 + spy[g]) - 1), retorno_ref_exposicao=mr["retorno_total"], retorno_caixa=float(np.prod(1 + rf[g]) - 1)))
        refd.append(pd.DataFrame(diarias))
    m, c = pd.DataFrame(met), pd.concat(cons, ignore_index=True)
    csv(pd.concat(refd), "principais/referencias_retorno_diario.csv")
    csv(m, "principais/metricas.csv")
    csv(pd.DataFrame(ref), "principais/referencias.csv")
    csv(pd.DataFrame(alfas), "principais/alfa_fatores.csv")
    csv(pd.concat(ics, ignore_index=True), "principais/sharpe_ic.csv")
    csv(c, "principais/contrastes_contra_A.csv")
    csv(pd.DataFrame(conref), "principais/contrastes_contra_referencias.csv")
    csv(pd.DataFrame(anual), "principais/resultados_por_ano.csv")
    ops = pd.concat([res[(b, r)].operacoes for b in cx.blocos for r in REGRAS], ignore_index=True)
    csv(ops[COLS_OP], "principais/operacoes.csv", 6)
    d = pd.concat([res[(b, r)].diario.assign(amostra=b, regra=r) for b in cx.blocos for r in REGRAS], ignore_index=True)
    csv(d[["amostra", "regra", "data", "patrimonio", "caixa", "a_receber", "acoes", "peso_acoes", "n_posicoes", "juros", "proventos", "custos", "compras", "vendas", "ret"]],
        "principais/patrimonio_diario.csv", 6)
    od = pd.concat([res[(b, r)].ordens.assign(amostra=b, regra=r) for b in cx.blocos for r in REGRAS], ignore_index=True)
    od["data"], od["id"] = cx.p.datas[od.k], cx.p.ids[od.j]
    od["ticker"] = cx.p.tickers[cx.p.tk[od.k, od.j]]
    od["motivo_da_situacao"] = od.situacao
    cols = ["amostra", "regra", "data", "ticker", "id", "ordem_no_ranking", "adv20", "situacao", "limite", "reserva", "preco_execucao"]
    csv(od[cols], "volumosos/ordens_completas.csv", 4)
    csv(od[od.situacao.isin(["executada", "cancelada_abertura_inviavel"])][cols], "principais/ordens_enviadas.csv", 4)
    q = od.groupby(["amostra", "regra", "situacao", "limite"]).size().rename("ordens").reset_index()
    csv(q, "principais/ordens_resumo.csv")
    s = pd.concat(cx.sinais.values(), ignore_index=True)
    csv(s[["amostra", "regra", "data", "data_rompimento", "ticker", "id", "cik", "resistencia", "fechamento", "rvol", "sma50", "sma200", "atr_antes", "atr_ref", "atr_t",
           "amplitude15", "eficiencia15", "adv20"]], "volumosos/sinais.csv", 6)
    csv(s.groupby(["amostra", "regra"]).agg(sinais=("t", "size"), datas=("t", "nunique"), papeis=("id", "nunique")).reset_index(), "principais/sinais_resumo.csv")
    rt = pd.concat([x.assign(amostra=b) for b, x in cx.retestes.items()])
    csv(rt.groupby(["amostra", "resultado"]).size().rename("rompimentos").reset_index(), "principais/retestes_resumo.csv")


if __name__ == "__main__":
    cx = montar()
    for etapa in sys.argv[1:]:
        dict(carteiras=carteiras, avaliar=avaliar)[etapa](cx)
