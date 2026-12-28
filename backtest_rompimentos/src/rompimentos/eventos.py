"""Estudo de eventos: qualidade do sinal, separada do resultado das carteiras.

Eventos do mesmo papel se sobrepõem e papéis diferentes andam juntos no mesmo dia. Por isso a
incerteza vem de bootstrap por blocos de datas, nunca de um teste que trate eventos como independentes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numba import njit, prange

from .avaliacao import indices_blocos
from .carteira import Mercado
from .protocolo import Bloco

OK, CENSURADO, ATRASADO, TERMINAL, INVIAVEL = 0, 1, 2, 3, 4


@njit(cache=True, parallel=True)
def _eventos(e, j, preco, hs, fim, O, H, L, Cm, M, cumD, ultima, spyO, spyD, c):
    n, nh = len(e), len(hs)
    ret, exc, mae, mfe = np.full((n, nh), np.nan), np.full((n, nh), np.nan), np.full((n, nh), np.nan), np.full((n, nh), np.nan)
    st = np.zeros((n, nh), np.int8)
    for i in prange(n):
        ei, ji, p0 = e[i], j[i], preco[i]
        if ei > fim or np.isnan(p0):
            st[i, :] = CENSURADO if ei > fim else INVIAVEL
            continue
        m0 = M[ei, ji]
        for q in range(nh):
            x = ei + hs[q]
            if x > fim:
                st[i, q] = CENSURADO
                continue
            k, custo, s = x, c, OK
            while k <= fim and np.isnan(O[k, ji]) and k <= ultima[ji]:
                k += 1
            if k > ultima[ji]:                                   # deixou de negociar: último fechamento, sem custo de venda
                k = max(min(ultima[ji] + 1, fim), ei)
                val, custo, s = Cm[k, ji], 0.0, TERMINAL
            elif k > fim:                                        # suspenso até a fronteira: último valor conhecido
                k, s = fim, ATRASADO
                val = Cm[k, ji]
            else:
                val = O[k, ji]
                s = ATRASADO if k > x else OK
            st[i, q] = s
            div = (cumD[k, ji] - cumD[ei, ji]) / m0
            ret[i, q] = ((1 - custo) * val * M[k, ji] / m0 + div) / ((1 + c) * p0) - 1
            exc[i, q] = ret[i, q] - ((spyO[k] + spyD[k] - spyD[ei]) / spyO[ei] - 1)
            a = b = val * M[k, ji]
            for z in range(ei, min(k, x)):
                if not np.isnan(L[z, ji]):
                    a, b = min(a, L[z, ji] * M[z, ji]), max(b, H[z, ji] * M[z, ji])
            mae[i, q], mfe[i, q] = a / (p0 * m0) - 1, b / (p0 * m0) - 1
    return ret, exc, mae, mfe, st


def proventos_acumulados(m: Mercado, c: float) -> np.ndarray:
    """Soma, até k, dos proventos por ação na base ajustada (provento × ações por ação inicial na véspera)."""
    p = m.p
    D = np.zeros((p.T, p.N))
    for d, js in m.prov.items():
        for j, xs in js.items():
            for v, _, tipo in xs:
                D[d, j] += v * p.M[max(d - 1, 0), j] * (1 - c if tipo == "cisao" else 1)
    return np.cumsum(D, axis=0)


def avaliar(m: Mercado, s: pd.DataFrame, b: Bloco, hs: list[int], c: float, preco: np.ndarray | None = None,
            e: np.ndarray | None = None) -> pd.DataFrame:
    """Acrescenta ret_h, exc_h, mae_h, mfe_h e status_h a cada sinal. Entrada padrão: abertura do pregão seguinte."""
    p = m.p
    j = s.j.to_numpy()
    e = s.t.to_numpy() + 1 if e is None else e
    if preco is None:
        preco = np.where(e <= b.fim, p.O[np.minimum(e, p.T - 1), j], np.nan)
    spyD = np.cumsum(p.spy.D.to_numpy())
    r = _eventos(e, j, preco, np.array(hs), b.fim, p.O, p.H, p.L, m.C_marca, p.M, proventos_acumulados(m, c), m.ultima, p.spy.O.to_numpy(), spyD, c)
    out = s.copy()
    out["e"], out["preco_entrada"] = e, preco
    for nome, x in zip(("ret", "exc", "mae", "mfe", "status"), r):
        for q, h in enumerate(hs):
            out[f"{nome}_{h}"] = x[:, q]
    return out


def marcar_sobreposicao(ev: pd.DataFrame, emp: np.ndarray, h: int) -> pd.Series:
    """Verdadeiro se a mesma empresa teve outro evento da mesma regra nos h pregões anteriores."""
    d = pd.DataFrame(dict(regra=ev.regra.to_numpy(), emp=emp[ev.t, ev.j], t=ev.t.to_numpy()), index=ev.index).sort_values(["regra", "emp", "t"], kind="stable")
    ant = d.groupby(["regra", "emp"]).t.diff()
    return (ant < h).reindex(ev.index)


# ------------------------------------------------------------------ resumo com incerteza por blocos de datas
class Blocos:
    def __init__(self, b: Bloco, cfg: dict):
        a = cfg["avaliacao"]["bootstrap"]
        self.b, self.n = b, b.fim - b.ini + 1
        self.idx = indices_blocos(self.n, a["bloco"], a["reamostragens"], a["semente"])
        self.q = [(1 - a["ic"]) / 2, 1 - (1 - a["ic"]) / 2]

    def media(self, t: np.ndarray, x: np.ndarray) -> tuple[float, float]:
        """IC da média de eventos: razão de somas por data, blocos de datas reamostrados."""
        ok = ~np.isnan(x)
        s = np.bincount(t[ok] - self.b.ini, weights=x[ok], minlength=self.n)
        n = np.bincount(t[ok] - self.b.ini, minlength=self.n).astype(float)
        if (n > 0).sum() < 2:
            return np.nan, np.nan
        with np.errstate(invalid="ignore", divide="ignore"):
            r = s[self.idx].sum(1) / n[self.idx].sum(1)
        return tuple(np.nanquantile(r, self.q))

    def media_de_datas(self, t: np.ndarray, x: np.ndarray) -> tuple[float, float]:
        return self.media(t, x)                                   # uma observação por data


def resumir(ev: pd.DataFrame, bl: Blocos, hs: list[int]) -> pd.DataFrame:
    linhas = []
    for r, g in ev.groupby("regra"):
        for h in hs:
            x, st = g[f"ret_{h}"].to_numpy(), g[f"status_{h}"].to_numpy()
            ok = ~np.isnan(x)
            y, z = x[ok], g[f"exc_{h}"].to_numpy()
            ic, ie = bl.media(g.t.to_numpy(), x), bl.media(g.t.to_numpy(), z)
            linhas.append(dict(
                regra=r, h=h, sinais=len(g), entradas_inviaveis=int((st == INVIAVEL).sum()), censurados=int((st == CENSURADO).sum()), observados=int(ok.sum()),
                saidas_atrasadas=int((st == ATRASADO).sum()), terminais=int((st == TERMINAL).sum()), datas=int(g.t[ok].nunique()),
                sobrepostos=float(g.sobreposto[ok].mean()), media=y.mean(), ic_inf=ic[0], ic_sup=ic[1], mediana=np.median(y), taxa_acerto=(y > 0).mean(),
                p5=np.quantile(y, .05), p95=np.quantile(y, .95), mae_medio=g[f"mae_{h}"].mean(), mae_mediano=g[f"mae_{h}"].median(),
                mfe_medio=g[f"mfe_{h}"].mean(), mfe_mediano=g[f"mfe_{h}"].median(), excesso_spy=np.nanmean(z), exc_ic_inf=ie[0], exc_ic_sup=ie[1]))
    return pd.DataFrame(linhas)


def aceitos_contra_descartados(ev: pd.DataFrame, ind_regra: dict[str, np.ndarray], bl: Blocos, hs: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Entre os sinais de A: aprovados × rejeitados por cada filtro, nas datas em que há ambos."""
    a = ev[ev.regra == "A"]
    dif, dist = [], []
    for r, mat in ind_regra.items():
        ac = mat[a.t, a.j]
        for h in hs:
            x = a[f"ret_{h}"].to_numpy()
            ok = ~np.isnan(x)
            g = pd.DataFrame(dict(t=a.t.to_numpy()[ok], ac=ac[ok], x=x[ok])).groupby(["t", "ac"]).x.mean().unstack()
            g = g.dropna()
            d = (g[True] - g[False]) if len(g) else pd.Series(dtype=float)
            ic = bl.media_de_datas(d.index.to_numpy(), d.to_numpy()) if len(d) > 1 else (np.nan, np.nan)
            dif.append(dict(regra=r, h=h, datas_com_ambos=len(d), media_aceitos=g[True].mean() if len(g) else np.nan,
                            media_descartados=g[False].mean() if len(g) else np.nan, diferenca=d.mean() if len(d) else np.nan, ic_inf=ic[0], ic_sup=ic[1],
                            datas_favoraveis=float((d > 0).mean()) if len(d) else np.nan))
            for nome, y in (("aceitos", x[ok & ac]), ("descartados", x[ok & ~ac])):
                if len(y):
                    q = np.quantile(y, [.05, .25, .5, .75, .95])
                    dist.append(dict(regra=r, h=h, grupo=nome, n=len(y), media=y.mean(), desvio=y.std(ddof=1), taxa_acerto=(y > 0).mean(),
                                     p5=q[0], p25=q[1], mediana=q[2], p75=q[3], p95=q[4]))
    return pd.DataFrame(dif), pd.DataFrame(dist)


def e_contra_a(m: Mercado, ret: pd.DataFrame, b: Bloco, bl: Blocos, cfg: dict, c: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Por rompimento original: A comprada em t+1 × esperar o reteste, ambas com saída na abertura de t+11."""
    x = cfg["eventos"]["e_contra_a"]["saida_comum"]
    r = ret[(ret.resultado != "sem_atr") & (ret.t + x <= b.fim)].reset_index(drop=True)
    t, j = r.t.to_numpy(), r.j.to_numpy()
    acum = np.cumsum(np.log1p(m.rf))
    a = avaliar(m, r[["j", "t"]], b, [x - 1], c)
    so_caixa = np.exp(acum[t + x] - acum[t + 1]) - 1
    ya = a[f"ret_{x - 1}"].to_numpy()
    r["ret_a"] = np.where(np.isnan(ya), so_caixa, ya)                               # abertura inviável: fica em caixa
    r["ret_e"], r["ret_entrada"], r["comprou"], r["desconto"] = so_caixa, np.nan, False, np.nan
    comprados = np.flatnonzero(r.resultado == "comprado")
    for h in range(1, x):
        k = comprados[(t + x - (r.u + 1))[comprados] == h]
        if len(k) == 0:
            continue
        v = avaliar(m, pd.DataFrame(dict(j=j[k], t=r.u.to_numpy()[k])), b, [h], c)
        y = v[f"ret_{h}"].to_numpy()
        ok = ~np.isnan(y)
        kk, u1 = k[ok], r.u.to_numpy()[k[ok]] + 1
        r.loc[kk, "ret_entrada"] = y[ok]
        r.loc[kk, "ret_e"] = np.exp(acum[u1] - acum[t[kk] + 1]) * (1 + y[ok]) - 1
        r.loc[kk, "comprou"] = True
        r.loc[kk, "desconto"] = v.preco_entrada.to_numpy()[ok] * m.p.M[u1, j[kk]] / (m.p.O[t[kk] + 1, j[kk]] * m.p.M[t[kk] + 1, j[kk]]) - 1
    r["dif"] = r.ret_e - r.ret_a
    lin = []
    for nome, col in (("A: compra em t+1", "ret_a"), ("E: espera o reteste", "ret_e"), ("E − A", "dif")):
        y = r[col].to_numpy()
        ic = bl.media(t, y)
        lin.append(dict(politica=nome, rompimentos=len(r), media=y.mean(), ic_inf=ic[0], ic_sup=ic[1], mediana=np.median(y), taxa_acerto=(y > 0).mean(),
                        p5=np.quantile(y, .05), p95=np.quantile(y, .95), desvio=y.std(ddof=1),
                        razao_ganho_perda=y[y > 0].mean() / abs(y[y <= 0].mean()) if (y > 0).any() and (y <= 0).any() else np.nan))
    razao = lambda v: v[v > 0].mean() / abs(v[v <= 0].mean()) if (v > 0).any() and (v <= 0).any() else np.nan
    grupo = r.resultado.replace(dict(cancelado_minima="cancelado", cancelado_fechamento="cancelado", confirmado_inelegivel="cancelado"))
    g = r.assign(grupo=np.where(r.comprou, "comprado", np.where(grupo == "comprado", "abertura_inviavel", grupo))).groupby("grupo")
    dec = g.agg(rompimentos=("t", "size"), ret_a=("ret_a", "mean"), ret_e=("ret_e", "mean"), dif=("dif", "mean"), acerto_a=("ret_a", lambda v: (v > 0).mean()),
                razao_a=("ret_a", razao), ret_entrada=("ret_entrada", "mean"), acerto_entrada=("ret_entrada", lambda v: (v.dropna() > 0).mean()),
                razao_entrada=("ret_entrada", razao), desconto=("desconto", "mean")).reset_index()
    dec["parcela"] = dec.rompimentos / len(r)
    dec["contribuicao_na_diferenca"] = dec.parcela * dec.dif
    return pd.DataFrame(lin), dec, r


def falha_do_rompimento(m: Mercado, s: pd.DataFrame, b: Bloco, n: int = 5) -> np.ndarray:
    """1 se algum fechamento dos n pregões após a confirmação ficar abaixo da resistência original; NaN se a amostra acabar antes."""
    p, t, j, R = m.p, s.t.to_numpy(), s.j.to_numpy(), s.R.to_numpy()
    f = np.zeros(len(s))
    for q in range(1, n + 1):
        k = np.minimum(t + q, p.T - 1)
        c = p.C[k, j] * p.M[k, j]
        f = np.where((t + q <= b.fim) & (c < R * (1 - 1e-9)), 1.0, f)
    return np.where((f == 0) & (t + n > b.fim), np.nan, f)


def regimes(m: Mercado, vix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Regime conhecido na véspera de cada pregão: SPY acima da SMA200 e tercil do VIX em 252 pregões."""
    spy = m.p.spy.C
    acima = (spy > spy.rolling(200).mean()).where(spy.rolling(200).mean().notna()).shift(1).to_numpy(dtype=float)
    return acima, tercis_vix(vix)


def tercis_vix(v: np.ndarray, n: int = 252) -> np.ndarray:
    """v pode começar antes do painel; devolve 0, 1 ou 2 pelo valor da véspera nos n pregões até a véspera."""
    s = pd.Series(v)
    q1, q2 = s.rolling(n).quantile(1 / 3), s.rolling(n).quantile(2 / 3)
    t = np.where(s <= q1, 0.0, np.where(s <= q2, 1.0, 2.0))
    t[q1.isna()] = np.nan
    return pd.Series(t).shift(1).to_numpy()
