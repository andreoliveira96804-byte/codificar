"""Auditoria: refaz operações a partir dos arquivos brutos, por outro caminho, e testa a contabilidade.

O recálculo usa pandas sobre os arquivos do fornecedor e ajusta o passado para a base de t (o painel
faz o contrário, leva tudo para a frente). Só a ligação ticker↔papel vem do painel.
"""
from __future__ import annotations

import dataclasses
import sys
from functools import lru_cache

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .ajustes import correcoes
from .caminhos import BRUTOS, RESULTADOS
from .carteira import Mercado, Parametros, candidatos, simular
from .contexto import Contexto, csv, ler, montar
from .protocolo import REGRAS
from . import sinais


@lru_cache(maxsize=4000)
def _dia(d: str) -> pd.DataFrame:
    return pq.read_table(BRUTOS / "diario" / f"{d}.parquet", columns=["ticker", "abertura", "maxima", "minima", "fechamento", "volume"])


def _serie_bruta(cx: Contexto, j: int, k0: int, k1: int) -> pd.DataFrame:
    """Barras diárias brutas + volume regular, um arquivo por pregão."""
    p, linhas = cx.p, []
    for k in range(k0, k1 + 1):
        if p.tk[k, j] < 0:
            continue
        tk = str(p.tickers[p.tk[k, j]])
        t = _dia(str(p.datas[k]))
        r = t.filter(pc.equal(t["ticker"], tk)).to_pylist()
        if r:
            linhas.append(dict(k=k, data=p.datas[k], tk=tk, O=r[0]["abertura"], H=r[0]["maxima"], L=r[0]["minima"], C=r[0]["fechamento"], Vt=r[0]["volume"]))
    s = pd.DataFrame(linhas)
    ext = []
    for tk in s.tk.unique():
        f = BRUTOS / "intradiario" / f"{tk}.parquet"
        if f.exists():
            q = pd.read_parquet(f, columns=["data", "v_pre", "v_pos"])
            ext.append(q.assign(tk=tk))
    s = s.merge(pd.concat(ext), on=["data", "tk"], how="left")
    s["V"] = s.Vt - s.v_pre - s.v_pos
    return s.set_index("k")


def _splits_brutos(tks: set[str], d0: str, d1: str) -> dict[str, float]:
    cor = correcoes()
    s = pd.read_parquet(BRUTOS / "splits.parquet")
    s = s[s.ticker.isin(tks) & (s.execution_date > d0) & (s.execution_date <= d1)]
    out = {}
    for r in s.itertuples():
        cisao = r.split_from in (100, 1000) and r.split_to % r.split_from
        if not cisao and (r.ticker, r.execution_date) not in {(x["ticker"], x["data"]) for x in cor["splits_falsos"]}:
            out[r.execution_date] = r.split_to / r.split_from
    for x in cor["splits_ausentes"]:
        if x["ticker"] in tks and d0 < x["data"] <= d1:
            out[x["data"]] = x["para"] / x["de"]
    return out


def refazer(cx: Contexto, o) -> dict:
    """Refaz uma operação do zero. ``o``: linha da tabela de operações."""
    regra, j, t0, t = o.regra, int(o.j), int(o.t_rompimento), int(o.t)
    k_fim = int(o.k_saida)
    s = _serie_bruta(cx, j, 0, k_fim)
    sp = _splits_brutos(set(s.tk), str(cx.p.datas[0]), str(cx.p.datas[k_fim]))
    # ajusta para a base de t0: o que veio antes do split divide pela razão
    f = pd.Series(1.0, index=s.index)
    for d, r in sp.items():
        f[s.data >= d] *= r
    f = f / f[t0]
    a = pd.DataFrame({c: s[c] * f for c in "OHLC"})
    a["V"] = s.V / f
    pos = {k: i for i, k in enumerate(a.index)}
    i0 = pos[t0]
    h = a.iloc[:i0 + 1]
    tr = pd.concat([h.H - h.L, (h.H - h.C.shift()).abs(), (h.L - h.C.shift()).abs()], axis=1).max(axis=1)[1:].to_numpy()
    atr = np.full(len(h), np.nan)
    atr[14] = tr[:14].mean()
    for i in range(15, len(h)):
        atr[i] = (atr[i - 1] * 13 + tr[i - 1]) / 14
    R = h.H.iloc[-21:-1].max()
    x = dict(R20=R, rvol=h.V.iloc[-1] / h.V.iloc[-21:-1].mean(), sma50=h.C.iloc[-50:].mean(), sma200=h.C.iloc[-200:].mean(), atr_vespera=atr[-2],
             atr_ref=atr[-22:-2].mean())
    q = h.iloc[-16:-1]
    x["amplitude"] = q.H.iloc[1:].max() / q.L.iloc[1:].min() - 1
    x["eficiencia"] = abs(q.C.iloc[-1] - q.C.iloc[0]) / q.C.diff().abs().sum()
    c0 = h.C.iloc[-1]
    regra_ok = dict(A=c0 > R, B=c0 > R and x["rvol"] >= 2, C=c0 > R and c0 > x["sma50"] and c0 > x["sma200"], D=c0 > R and x["atr_vespera"] <= .8 * x["atr_ref"],
                    F=c0 > R and x["amplitude"] <= .08 and x["eficiencia"] <= .30, E=c0 > R)[regra]
    conf = t0
    if regra == "E":
        faixa, conf = .25 * x["atr_vespera"], None
        for u in range(t0 + 1, t0 + 6):
            if u not in pos:
                continue
            l, c = a.L[u], a.C[u]
            if l < R - faixa or c < R:
                break
            if l <= R + faixa:
                conf = u
                break
    # elegibilidade na confirmação, em valores nominais
    ant = s.loc[:t - 1].iloc[-20:]
    eleg = len(s.loc[:t - 1]) >= 200 and ant.C.iloc[-1] >= 5 and (ant.C * ant.V).mean() >= 1e7
    # execução e resultado
    e = t + 1
    qtd = o.valor_entrada / s.O[e]
    dv = pd.read_parquet(BRUTOS / "dividendos.parquet", columns=["ticker", "ex_dividend_date", "cash_amount", "currency", "dividend_type", "pay_date"])
    dv = dv[dv.ticker.isin(set(s.loc[e:].tk)) & (dv.ex_dividend_date > str(cx.p.datas[e])) & (dv.ex_dividend_date <= str(cx.p.datas[k_fim]))].drop_duplicates()
    prov = sum(r.cash_amount * qtd * f[s.index[s.data < r.ex_dividend_date][-1]] / f[e] for r in dv.itertuples())
    if o.motivo == "saida_administrativa_fronteira":
        ps = s.C[k_fim]
    elif o.motivo == "evento_terminal":
        ps = s.C.iloc[-1]
    else:
        ps = s.O[k_fim]
    q_s = qtd * f.iloc[-1] / f[e]
    cv = 0.0 if o.motivo == "evento_terminal" else q_s * ps * .001
    pnl = q_s * ps - o.valor_entrada + prov - o.valor_entrada * .001 - cv
    return dict(regra=regra, ticker=o.ticker, data_rompimento=o.data_rompimento, data_confirmacao=o.data_confirmacao, data_entrada=o.data_entrada, data_saida=o.data_saida,
                motivo=o.motivo, resistencia=R, fechamento=c0, **x, regra_confirmada=bool(regra_ok and conf == t), elegivel=bool(eleg), abertura_entrada=s.O[e], preco_saida=ps,
                provento_usd=prov, resultado_refeito=pnl, resultado_simulador=o.resultado, prazo_ok=bool(k_fim - e == 10 or o.motivo != "prazo"),
                diferencas=max(abs(R - o.resistencia * cx.p.M[t, j] / cx.p.M[t0, j]) / R, abs(s.O[e] - o.preco_entrada) / o.preco_entrada, abs(ps - o.preco_saida) / o.preco_saida,
                               abs(x["atr_vespera"] - o.atr_antes * cx.p.M[t, j] / cx.p.M[t0, j]) / x["atr_vespera"], abs(pnl - o.resultado) / o.valor_entrada))


def cinco_por_regra(cx: Contexto) -> pd.DataFrame:
    res, a = ler("carteiras"), cx.cfg["auditoria"]
    linhas = []
    for r in REGRAS:
        o = res[("teste_final", r)].operacoes
        for x in o.sample(a["operacoes_por_regra"], random_state=a["semente"]).sort_values("e").itertuples():
            linhas.append(refazer(cx, x))
    d = pd.DataFrame(linhas)
    csv(d, "auditoria/cinco_operacoes_por_regra.csv", 6)
    return d


def futuro_perturbado(cx: Contexto, corte: str = "2024-06-28") -> pd.DataFrame:
    """Embaralha todas as barras depois do corte e confere que nada anterior muda."""
    k, g = cx.p.indice(corte), np.random.default_rng(42)
    q = dataclasses.replace(cx.p, **{c: getattr(cx.p, c).copy() for c in ("O", "H", "L", "C", "V", "M")})
    f = np.exp(g.normal(0, .2, q.C[k + 1:].shape))
    for c in ("O", "H", "L", "C"):
        getattr(q, c)[k + 1:] *= f
    q.V[k + 1:] *= g.uniform(.2, 5, q.V[k + 1:].shape)
    q.M[k + 1:] *= 2
    ind = sinais.calcular(q, cx.cfg)
    m, b = Mercado(q, ind, cx.rf), cx.blocos["teste_final"]
    s, _ = sinais.tabela(q, ind, cx.cfg, b)
    orig, linhas = ler("carteiras"), []
    ig = lambda x, y, c: x[x[c] <= k].reset_index(drop=True).equals(y[y[c] <= k].reset_index(drop=True))
    for r in REGRAS:
        n = simular(m, candidatos(s[s.regra == r]), b, Parametros.do_protocolo(cx.cfg))
        v = orig[("teste_final", r)]
        s0 = cx.sinais["teste_final"]
        c = ["j", "t", "R", "rvol", "sma200", "atr_t", "adv20"]
        linhas.append(dict(regra=r, corte=corte, sinais_iguais=ig(s0[s0.regra == r][c], s[s.regra == r][c], "t"),
                           ordens_iguais=ig(v.ordens[["k", "j", "ordem_no_ranking", "limite", "reserva"]], n.ordens[["k", "j", "ordem_no_ranking", "limite", "reserva"]], "k"),
                           patrimonio_igual=ig(v.diario[["k", "patrimonio", "caixa", "acoes"]], n.diario[["k", "patrimonio", "caixa", "acoes"]], "k"),
                           futuro_mudou=not np.isclose(v.diario.patrimonio.iloc[-1], n.diario.patrimonio.iloc[-1])))
    d = pd.DataFrame(linhas)
    csv(d, "auditoria/futuro_perturbado.csv")
    return d


def reconciliar(cx: Contexto) -> pd.DataFrame:
    """Reconstrói o patrimônio diário só com a lista de operações e compara com o do simulador."""
    linhas = []
    for (b, r), x in ler("carteiras").items():
        d, o, p, bl = x.diario, x.operacoes, cx.p, cx.blocos[b]
        T = len(d)
        acoes, fluxo, receb = np.zeros(T), np.zeros(T), np.zeros(T)
        for q in o.itertuples():
            j, e, s = q.j, q.e, q.k_saida
            k = np.arange(e, s)
            n = q.qtd_entrada * p.M[:, j] / p.M[e, j]
            acoes[k - bl.ini] += n[k] * cx.m.C_marca[k, j]
            fluxo[e - bl.ini] -= q.qtd_entrada * q.preco_entrada * 1.001
            fluxo[s - bl.ini] += n[s] * q.preco_saida * (1 if q.motivo == "evento_terminal" else .999)
            for z in range(e + 1, s + 1 if q.motivo != "saida_administrativa_fronteira" else s + 1):
                for v, pg, tipo in cx.m.prov.get(z, {}).get(j, ()):
                    val = n[z - 1] * v * (.999 if tipo == "cisao" else 1)
                    receb[z - bl.ini:] += val
                    pg = max(pg, z)
                    if pg <= bl.fim:
                        receb[pg - bl.ini:] -= val
                        fluxo[pg - bl.ini] += val
        caixa = np.zeros(T)
        caixa[0] = 1e5
        for i in range(1, T):
            caixa[i] = caixa[i - 1] * (1 + cx.rf[bl.ini + i]) + fluxo[i]
        erro = np.abs(caixa + receb + acoes - d.patrimonio.to_numpy())
        preco = d.acoes.diff() - d.compras + d.vendas
        ident = (d.patrimonio.diff() - (preco + d.proventos + d.juros - d.custos))[1:].abs().max()
        emp = pd.DataFrame(dict(emp=p.emp[o.t, o.j], e=o.e, s=o.k_saida)).sort_values(["emp", "e"])
        sobre = ((emp.emp == emp.emp.shift()) & (emp.e < emp.s.shift())).sum()
        linhas.append(dict(amostra=b, regra=r, operacoes=len(o), erro_max_reconstrucao_usd=erro.max(), erro_max_identidade_usd=ident, caixa_minimo=d.caixa.min(),
                           max_posicoes=int(d.n_posicoes.max()), empresas_sobrepostas=int(sobre), peso_max_na_reserva=float(((o.valor_entrada + o.custo_compra) / o.patrimonio_ref).max()),
                           fracao_max_adv=float(((o.valor_entrada + o.custo_compra) / o.adv20).max()), patrimonio_final=d.patrimonio.iloc[-1],
                           soma_operacoes=o.resultado.sum(), juros=d.juros.sum()))
    d = pd.DataFrame(linhas)
    csv(d, "auditoria/reconciliacao.csv", 8)
    return d


def saltos_em_posicao(cx: Contexto, limite: float = .15) -> pd.DataFrame:
    """Saltos de abertura ≥ 15% com posição aberta: candidatos a evento corporativo não tratado."""
    p, linhas = cx.p, []
    for (b, r), x in ler("carteiras").items():
        for q in x.operacoes.itertuples():
            for k in range(q.e + 1, q.k_saida + 1):
                if np.isnan(p.O[k, q.j]):
                    continue
                pv = sum(v for v, _, _ in cx.m.prov.get(k, {}).get(q.j, ()))
                g = (p.O[k, q.j] * p.M[k, q.j] / p.M[k - 1, q.j] + pv) / cx.m.C_marca[k - 1, q.j] - 1
                if abs(g) >= limite:
                    linhas.append(dict(amostra=b, regra=r, ticker=q.ticker, empresa=q.empresa[:40], data=p.datas[k], fechamento_anterior=cx.m.C_marca[k - 1, q.j], abertura=p.O[k, q.j],
                                       salto=g, volume_relativo=p.V[k, q.j] / np.nanmean(p.V[k - 20:k, q.j]), provento=pv))
    d = pd.DataFrame(linhas)
    csv(d, "auditoria/saltos_em_posicao.csv", 4)
    return d


def inferencia_refeita(cx: Contexto, semente: int = 7) -> pd.DataFrame:
    """Refaz os contrastes principais só com os CSVs publicados, com outro código de sorteio e outra semente."""
    d, r, c = (pd.read_csv(RESULTADOS / "principais" / f"{n}.csv") for n in ("patrimonio_diario", "referencias_retorno_diario", "contrastes_contra_A"))
    b, partes = cx.cfg["avaliacao"]["bootstrap"], []
    for am, g in c.groupby("amostra", sort=False):
        ret = d[d.amostra == am].pivot(index="data", columns="regra", values="patrimonio").pct_change().dropna()
        ex = ret.sub(r[r.amostra == am].set_index("data").caixa_rf, axis=0).to_numpy()
        n, q, rng = len(ex), b["bloco"], np.random.default_rng(semente)

        def sharpe(m: np.ndarray) -> np.ndarray:
            return np.sqrt(252) * m.mean(0) / m.std(0, ddof=1)
        boot = np.array([sharpe(ex[(rng.integers(0, n - q + 1, -(-n // q))[:, None] + np.arange(q)).ravel()[:n]]) for _ in range(b["reamostragens"])])
        obs, dif = sharpe(ex)[1:] - sharpe(ex)[0], boot[:, 1:] - boot[:, :1]
        p = ((np.abs(dif - obs) >= np.abs(obs)).sum(0) + 1) / (len(dif) + 1)
        o, aj = np.argsort(p), np.empty(len(p))
        aj[o] = np.minimum(1, np.maximum.accumulate((len(p) - np.arange(len(p))) * p[o]))
        lim = np.quantile(dif, [.025, .975], axis=0)
        partes.append(g.assign(dif_refeita=obs, ic_inf_refeito=lim[0], ic_sup_refeito=lim[1], p_refeito=p, p_holm_refeito=aj))
    t = pd.concat(partes, ignore_index=True)
    csv(t, "auditoria/inferencia_refeita.csv")
    return t


if __name__ == "__main__":
    cx = montar()
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 400)
    for etapa in sys.argv[1:]:
        print(etapa, "\n", globals()[etapa](cx).to_string(index=False), flush=True)
