"""O que acontece DEPOIS do dia do gap, conforme a nota ECT. Plano congelado em ``config/estudo_ect_depois.yaml``.

A janela de cada evento vai de G+1 a G+60, ou até a véspera do próximo evento da mesma ação. Nada do que acontece no
próprio dia do gap (G) conta como rompimento aqui; o dia do gap é assunto de ``ect_analise``.

O plano não previu nota liberada depois do fechamento de G+1. Nesses poucos eventos a janela começa no primeiro
fechamento em que a nota já podia ser usada; sem isso o rompimento anterior a ela usaria informação do futuro.
"""
from __future__ import annotations

import dataclasses
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from . import ect, eventos, sinais
from .caminhos import BRUTOS
from .ect import FAIXAS, Estudo
from .ect_analise import Analise, Sorteios, aparar, csv
from .protocolo import REGRAS, Bloco

DIAS, PRIMEIROS = ect.PASTA / "dias_depois_do_gap.parquet", ect.PASTA / "primeiros_sinais.parquet"
PRAZOS, HS, ATE = (5, 10, 20, 40, 60), (5, 10, 20), (5, 10, 20, 60)
TODO, ANTES, RECENTE = "2023 a 2026", "2023–2024", "2025–2026"
IC = ("ic_inf", "ic_sup", "p")


# ------------------------------------------------------------------ base
def fim_da_janela(g: np.ndarray, j: np.ndarray, T: int, n: int) -> np.ndarray:
    """Último pregão da janela: G+n, a véspera do próximo evento da mesma ação ou o fim dos dados."""
    d = pd.DataFrame(dict(g=g, j=j))
    prox = d.sort_values("g", kind="stable").groupby("j").g.shift(-1).reindex(d.index).fillna(T)
    return np.minimum(np.minimum(d.g + n, prox - 1), T - 1).to_numpy(int)


def sem_rompimento_antes(i: np.ndarray, A: np.ndarray) -> np.ndarray:
    """Verdadeiro enquanto o evento i ainda não teve rompimento em pregão anterior da janela. Espera as linhas em ordem de data."""
    r = pd.Series(np.asarray(A) == 1)
    return ((r.groupby(np.asarray(i)).cumsum() - r) == 0).to_numpy()


def seguir_reteste(es: Estudo, t: np.ndarray, j: np.ndarray) -> pd.DataFrame:
    """Regra E do protocolo a partir dos rompimentos dados, sem filtro de liquidez."""
    A = np.zeros_like(es.p.listado)
    A[t, j] = True
    return sinais.retestes(es.p, dataclasses.replace(es.ind, A=A, elegivel=~np.isnan(es.p.C)), es.cfg, es.bl)


def dias(es: Estudo, n: int) -> pd.DataFrame:
    """Uma linha por evento e pregão da janela, com as seis regras naquele fechamento, sem filtro de liquidez."""
    x, p = es.ev, es.p
    ge, je = x.g.to_numpy(), x.j.to_numpy()
    tam = np.maximum(fim_da_janela(ge, je, p.T, n) - ge, 0)
    i, idade = np.repeat(np.arange(len(x)), tam), np.concatenate([np.arange(1, k + 1) for k in tam])
    g, j = ge[i], je[i]
    t = g + idade
    ja = t >= x.e1.to_numpy()[i] - 1                                # a nota já podia ser usada naquele fechamento
    i, idade, g, j, t = (z[ja] for z in (i, idade, g, j, t))
    c = ect.classificar(p, es.ind, es.cfg, t, j)
    d = pd.DataFrame(dict(i=i, g=g, j=j, t=t, idade=idade, faixa=x.faixa.to_numpy()[i], nota=x.nota.to_numpy()[i], **{r: c[r].to_numpy() for r in "ABCDF"}))
    k0 = x.A.to_numpy() == 1
    e = seguir_reteste(es, np.r_[t[d.A == 1], ge[k0]], np.r_[j[d.A == 1], je[k0]])
    e = e[e.resultado == "comprado"][["j", "t", "u"]].rename(columns={"t": "t0", "u": "t"})
    d = d.merge(e, on=["j", "t"], how="left", validate="1:1")
    d["E"] = (d.t0 >= d.g).astype(float)                            # o rompimento original é do próprio evento
    Ca, Ha = p.C * p.M, p.H * p.M
    d["abaixo_do_gap"], d["acima_da_maxima"] = Ca[t, j] < Ca[g - 1, j], Ca[t, j] > Ha[g, j]
    d["desde_o_gap"], d["resistencia"], d["elegivel"] = Ca[t, j] / Ca[g, j] - 1, c.resistencia.to_numpy(), es.ind.elegivel[t, j]
    d["em_risco"] = sem_rompimento_antes(i, d.A) & d.A.notna()
    return d


def padrao(rompeu: np.ndarray, devolveu: np.ndarray, logo: int = 5) -> np.ndarray:
    """Um rótulo por evento a partir do pregão do primeiro rompimento e do primeiro fechamento abaixo do preço anterior ao gap (inf = nunca)."""
    return np.select([rompeu <= logo, np.isfinite(rompeu), np.isfinite(devolveu)], ["rompeu logo", "rompeu depois", "devolveu o gap"], "nem um nem outro")


# ------------------------------------------------------------------ análise
class Depois(Analise):
    def __init__(self, es: Estudo):
        super().__init__(es)
        self.pl2 = ect.plano("estudo_ect_depois")
        self.n, self.c, self.h = self.pl2["janela"]["pregoes"], self.pl2["resultado"]["custo_pb_por_lado"] / 1e4, self.pl2["resultado"]["principal"]
        self.tri = pd.Categorical(pd.PeriodIndex(es.p.datas, freq="Q").astype(str)).codes.astype(int)      # trimestre de cada pregão
        d = dias(es, self.n)
        d["q"] = self.tri[d.t]
        k = (d.em_risco | (d.A == 1)).to_numpy()                    # só estes pregões entram em alguma comparação de retorno
        d["exc_10"] = np.nan
        d.loc[k, "exc_10"] = eventos.avaliar(es.m, d.loc[k, ["j", "t"]], es.bl, [self.h], self.c)[f"exc_{self.h}"].to_numpy()
        self.d = d
        p = pd.concat([d[d[r] == 1].groupby("i", as_index=False).first().assign(regra=r) for r in REGRAS], ignore_index=True).drop(columns="exc_10")
        p = eventos.avaliar(es.m, p, es.bl, list(HS), self.c)
        p["data"] = es.p.datas[p.t]
        self.p = p.merge(self.x[["gap", "adv20", "atr_pct", "ret20_antes"]], left_on="i", right_index=True, validate="m:1")
        self.x["janela"] = d.groupby("i").idade.max().reindex(self.x.index).fillna(0).astype(int)
        um = lambda f: f.groupby("i").idade.min().reindex(self.x.index).fillna(np.inf)
        for r in REGRAS:
            self.x[f"ate_{r}"] = um(self.p[self.p.regra == r]).where(d[r].notna().groupby(d.i).any().reindex(self.x.index, fill_value=False))      # ausente = sem histórico para a regra
        self.x["ate_devolver"], self.x["ate_nova_maxima"] = um(d[d.abaixo_do_gap]), um(d[d.acima_da_maxima])

    # -------------------------------------------------------------- ajudas
    @staticmethod
    def periodos(data: pd.Series) -> list[tuple[str, np.ndarray]]:
        a = data.to_numpy(str) < "2025"
        return [(TODO, np.ones(len(a), bool)), (ANTES, a), (RECENTE, ~a)]

    def media(self, z: pd.DataFrame, col: str, t: str, h: int = 10, **rot) -> dict:
        y = z[col].to_numpy(float)
        n = int((~np.isnan(y)).sum())
        r = self._s(h).media(z[t].to_numpy(), y) if n >= 50 else dict(valor=np.nanmean(y) if n else np.nan, ic_inf=np.nan, ic_sup=np.nan, p=np.nan)
        return dict(**rot, casos=n, valor=r["valor"], **{k: r[k] for k in IC})

    def dif(self, z: pd.DataFrame, g: np.ndarray, col: str, t: str, q: str = "q", h: int = 10, **rot) -> dict:
        y, g = z[col].to_numpy(float), np.asarray(g, bool)
        ok = ~np.isnan(y)
        n1, n0 = int((ok & g).sum()), int((ok & ~g).sum())
        r = self._s(h).diferenca(z[t].to_numpy(), y, g, z[q].to_numpy()) if min(n1, n0) >= 50 else dict(valor=np.nan, ic_inf=np.nan, ic_sup=np.nan, erro_padrao=np.nan, p=np.nan)
        return dict(**rot, casos_1=n1, casos_0=n0, diferenca=r["valor"], erro_padrao=r["erro_padrao"], **{k: r[k] for k in IC})

    def alta_baixa(self, z: pd.DataFrame, col: str, t: str, **kw) -> dict:
        z = z[z.faixa != "média"]
        return self.dif(z, z.faixa == "alta", col, t, **kw)

    # -------------------------------------------------------------- 1. comportamento
    def comportamento(self) -> None:
        x = self.x
        bruto, spy = {0: pd.Series(1.0, x.index)}, {0: pd.Series(1.0, x.index)}
        for h in PRAZOS:                                            # sem custo, para poder encadear os trechos
            bruto[h], spy[h] = (1 + x[f"f_ret_{h}"]) * (1 + self.c) / (1 - self.c), 1 + x[f"f_ret_{h}"] - x[f"f_exc_{h}"]
        tre = {(a, b): (bruto[b] / bruto[a] - spy[b] / spy[a]).rename(f"tr_{a}_{b}") for a, b in zip((0, *PRAZOS), PRAZOS)}
        x = pd.concat([x, *tre.values()], axis=1)
        med, dif = [], []
        for per, k in self.periodos(x.gap_d):
            for (tipo, a, h), col in {**{("acumulado", 0, h): f"f_exc_{h}" for h in PRAZOS}, **{("trecho", a, b): f"tr_{a}_{b}" for a, b in tre}}.items():
                rot = dict(periodo=per, tipo=tipo, de=a, ate=h)
                for f in (*FAIXAS, "todas"):
                    z = x[k & ((x.faixa == f) | (f == "todas"))]
                    med.append(dict(**self.media(z, col, "g", h, **rot, faixa=f), bateu_spy=(z[col].dropna() > 0).mean()))
                dif.append(self.alta_baixa(x[k], col, "g", h=h, **rot))
        csv(pd.DataFrame(med), "depois_retorno")
        csv(pd.DataFrame(dif), "depois_retorno_alta_baixa")
        c, lin = x[x.f_exc_60.notna()], []
        for per, k in self.periodos(c.gap_d):
            for f in FAIXAS:
                z = c[k & (c.faixa == f)]
                lin += [dict(periodo=per, faixa=f, h=h, eventos=len(z), acima_spy=z[f"f_exc_{h}"].mean() if h else 0.0) for h in range(61)]
        csv(pd.DataFrame(lin), "depois_trajetoria")
        lin = []
        for ev, col in (("devolveu o gap", "ate_devolver"), ("fechou acima da máxima do gap", "ate_nova_maxima")):
            for k in ATE:
                w = x[x.janela >= k].assign(y=lambda z: (z[col] <= k).astype(float))
                lin += [self.media(w[(w.faixa == f) | (f == "todas")], "y", "g", evento=ev, ate=k, faixa=f) for f in (*FAIXAS, "todas")]
                lin.append(dict(evento=ev, ate=k, faixa="alta − baixa", **{("valor" if a == "diferenca" else a): b for a, b in self.alta_baixa(w, "y", "g").items() if a in ("diferenca", *IC)}))
        csv(pd.DataFrame(lin), "depois_gap_segurou")
        v = eventos.avaliar(self.es.m, x[["j"]].assign(t=x.g), self.es.bl, [20, 60], self.c, e=x.e1.to_numpy())
        v["faixa"], lin = x.faixa.to_numpy(), []
        for f in (*FAIXAS, "todas"):
            for h in (20, 60):
                z = v[((v.faixa == f) | (f == "todas")) & v[f"ret_{h}"].notna()]
                lin.append(dict(faixa=f, h=h, eventos=len(z), maior_alta_mediana=z[f"mfe_{h}"].median(), maior_queda_mediana=z[f"mae_{h}"].median(), subiu_mais_de_20=(z[f"ret_{h}"] > .2).mean(), caiu_mais_de_20=(z[f"ret_{h}"] < -.2).mean()))
        csv(pd.DataFrame(lin), "depois_extremos")
        w = x[(x.janela == self.n) & x.ate_A.notna()]
        w = w.assign(padrao=padrao(w.ate_A.to_numpy(), w.ate_devolver.to_numpy()))
        csv(pd.concat([w, w.assign(faixa="todas")]).groupby("faixa").padrao.value_counts(normalize=True).rename("parcela").reset_index().merge(pd.concat([w, w.assign(faixa="todas")]).groupby("faixa").size().rename("eventos"), on="faixa"), "depois_padroes")

    # -------------------------------------------------------------- 2. há rompimento? de que tipo?
    def frequencia(self) -> None:
        x, lin = self.x, []
        for r in REGRAS:
            for k in ATE:
                w = x[(x.janela >= k) & x[f"ate_{r}"].notna()].assign(y=lambda z: (z[f"ate_{r}"] <= k).astype(float))
                lin += [self.media(w[(w.faixa == f) | (f == "todas")], "y", "g", regra=r, ate=k, faixa=f) for f in (*FAIXAS, "todas")]
                lin.append(dict(regra=r, ate=k, faixa="alta − baixa", **{("valor" if a == "diferenca" else a): b for a, b in self.alta_baixa(w, "y", "g").items() if a in ("diferenca", *IC)}))
        csv(pd.DataFrame(lin), "depois_frequencia")
        w = x[(x.janela == self.n) & x.ate_A.notna()]
        csv(pd.DataFrame([dict(faixa=f, pregao=k, eventos=int((w.faixa == f).sum()), ja_rompeu=(w.ate_A[w.faixa == f] <= k).mean()) for f in FAIXAS for k in range(1, self.n + 1)]), "depois_curva")

    # -------------------------------------------------------------- 3. testes do plano
    def em_risco(self) -> pd.DataFrame:
        """Ações que ainda não romperam desde o gap, com a célula de comparação: faixa × trimestre × idade do gap."""
        r = self.d[self.d.em_risco].copy()
        lim = np.array(self.pl2["testes"]["idades_do_gap_em_D2"])
        r["grupo_idade"] = np.searchsorted(lim, r.idade)
        r["cel"] = pd.factorize(pd.Categorical(r.faixa).codes.astype(int) * 10_000 + r.q * 100 + r.grupo_idade, sort=True)[0]
        return r

    def testes(self) -> None:
        x, d = self.x, self.d
        pri, r = self.p[(self.p.regra == "A") & (self.p.faixa != "média")], self.em_risco()
        w = x[(x.janela >= 20) & x.ate_A.notna() & (x.faixa != "média")].assign(y=lambda z: (z.ate_A <= 20).astype(float))
        col = f"exc_{self.h}"
        print(csv(self.julgar([self.contraste(pri, pri.faixa == "alta", col, t="t", teste="D1", pergunta="depois do primeiro rompimento: nota alta − nota baixa"),
                               self.contraste(r, r.A == 1, "exc_10", t="t", q="cel", teste="D2", pergunta="rompeu − ainda não rompeu, mesma faixa, trimestre e idade do gap"),
                               self.contraste(w, w.faixa == "alta", "y", teste="D3", pergunta="parcela que rompe em até 20 pregões: nota alta − nota baixa")]), "depois_testes_principais").T.to_string())
        a, lin = d[d.A == 1], []
        for f in "BCDF":
            k = a[a[f].notna()]
            lin.append(self.contraste(k, k[f] == 1, "exc_10", t="t", teste=f, pergunta="entre os rompimentos da janela: aprovados − reprovados pelo filtro"))
        ret = seguir_reteste(self.es, a.t.to_numpy(), a.j.to_numpy())
        e = self.reteste = eventos.e_contra_a(self.es.m, ret, self.es.bl, eventos.Blocos(self.es.bl, self.es.cfg), self.es.cfg, self.c)[2]
        t, y = e.t.to_numpy(), e.dif.to_numpy()
        i, cedo = self.s.media(t, y), self.es.p.datas[t] < "2025"
        lin.append(dict(teste="E", pergunta="esperar o reteste − comprar logo, mesma saída", n_1=int(e.comprou.sum()), n_0=len(e), media_1=e.ret_e.mean(), media_0=e.ret_a.mean(), diferenca=i["valor"], ic_inf=i["ic_inf"], ic_sup=i["ic_sup"],
                        erro_padrao=i["erro_padrao"], p=i["p"], dif_2023_2024=y[cedo].mean(), dif_2025_2026=y[~cedo].mean(), dif_aparada=aparar(y).mean(), menor_efeito_visivel=2.8 * i["erro_padrao"], situacao=""))
        print(csv(self.julgar(lin), "depois_testes_tipos").T.to_string())
        lin = []
        for k in REGRAS:
            z = self.p[(self.p.regra == k) & (self.p.faixa != "média")]
            lin.append(self.contraste(z, z.faixa == "alta", col, t="t", teste=k, pergunta="primeiro sinal da regra: nota alta − nota baixa"))
        print(csv(self.julgar(lin), "depois_testes_regras").T.to_string())

    # -------------------------------------------------------------- 4. descrição por regra, período e idade
    def por_regra(self) -> None:
        p, x, lin, cor, dif = self.p, self.x, [], [], []
        for r in REGRAS:
            z = p[p.regra == r]
            for per, k in self.periodos(z.data):
                for f in (*FAIXAS, "todas"):
                    y = z[k & ((z.faixa == f) | (f == "todas"))]
                    lin += [dict(**self.media(y, f"exc_{h}", "t", h, regra=r, periodo=per, faixa=f, prazo=h), retorno=y[f"ret_{h}"].mean(), bateu_spy=(y[f"exc_{h}"].dropna() > 0).mean()) for h in HS]
                dif += [self.alta_baixa(z[k], f"exc_{h}", "t", h=h, regra=r, periodo=per, prazo=h) for h in HS]
                c = z[k & z[f"exc_{self.h}"].notna()]
                v = self.s.correlacao(c.t.to_numpy(), c.nota.to_numpy(), c[f"exc_{self.h}"].to_numpy(), c.q.to_numpy()) if len(c) >= 50 else dict(valor=np.nan, ic_inf=np.nan, ic_sup=np.nan, p=np.nan)
                cor.append(dict(regra=r, medida="resultado do primeiro sinal", periodo=per, casos=len(c), correlacao=v["valor"], **{a: v[a] for a in IC}))
            w = x[(x.janela == self.n) & x[f"ate_{r}"].notna()]
            for per, k in self.periodos(w.gap_d):
                c = w[k]
                y = np.isfinite(c[f"ate_{r}"]).to_numpy(float)
                v = self.s.correlacao(c.g.to_numpy(), c.nota.to_numpy(), y, c.q.to_numpy()) if min(y.sum(), (1 - y).sum()) >= 50 else dict(valor=np.nan, ic_inf=np.nan, ic_sup=np.nan, p=np.nan)
                cor.append(dict(regra=r, medida="ter o sinal em até 60 pregões", periodo=per, casos=int(y.sum()), correlacao=v["valor"], **{a: v[a] for a in IC}))
        csv(pd.DataFrame(lin), "depois_regras_por_nota")
        csv(pd.DataFrame(dif), "depois_regras_alta_baixa")
        csv(pd.DataFrame(cor), "depois_correlacao")

    def romper_ou_nao(self) -> None:
        r, lin = self.em_risco(), []
        dt = pd.Series(self.es.p.datas[r.t], index=r.index)
        for per, k in self.periodos(dt):
            for f in (*FAIXAS, "todas"):
                z = r[k & ((r.faixa == f) | (f == "todas"))]
                m = [self.media(z[z.A == v], "exc_10", "t")["valor"] for v in (1, 0)]
                lin.append(self.dif(z, z.A == 1, "exc_10", "t", q="cel", periodo=per, faixa=f, idade="1 a 60", media_rompeu=m[0], media_nao_rompeu=m[1]))
        for nome, a, b in (("1 a 5", 1, 5), ("6 a 20", 6, 20), ("21 a 60", 21, 60)):
            z = r[r.idade.between(a, b)]
            lin.append(self.dif(z, z.A == 1, "exc_10", "t", q="cel", periodo=TODO, faixa="todas", idade=nome))
        csv(pd.DataFrame(lin), "depois_romper_ou_nao")
        z, lin = self.p[self.p.regra == "A"], []
        for nome, a, b in (("1 a 5", 1, 5), ("6 a 20", 6, 20), ("21 a 60", 21, 60)):
            y = z[z.idade.between(a, b)]
            lin += [self.media(y[(y.faixa == f) | (f == "todas")], f"exc_{self.h}", "t", idade=nome, faixa=f) for f in (*FAIXAS, "todas")]
            c = self.alta_baixa(y, f"exc_{self.h}", "t")
            lin.append(dict(idade=nome, faixa="alta − baixa", casos=c["casos_1"] + c["casos_0"], valor=c["diferenca"], **{k: c[k] for k in IC}))
        csv(pd.DataFrame(lin), "depois_por_idade")

    def espera(self) -> None:
        """Comprar na abertura seguinte ao gap × esperar o primeiro rompimento. A mesma saída para as duas; dinheiro parado rende RF."""
        x, acum, lin = self.x, np.r_[0, np.cumsum(np.log1p(self.es.m.rf))], []
        juros = lambda a, b: np.exp(acum[b] - acum[a]) - 1           # caixa da abertura de a até a abertura de b
        q = self.p[self.p.regra == "A"].set_index("i")
        v = eventos.avaliar(self.es.m, q[["j", "t"]], self.es.bl, list(range(1, 61)), self.c)
        for H in (20, 60):
            w = x[x[f"f_exc_{H}"].notna() & x.ate_A.notna()]
            e1, sai = w.e1.to_numpy(), w.e1.to_numpy() + H
            ent = np.where(np.isfinite(w.ate_A), w.g + w.ate_A + 1, np.inf)
            falta = sai - ent
            y = np.array([juros(a, b) for a, b in zip(e1, sai)])
            comprou = falta >= 1
            for k in np.flatnonzero(comprou):
                r = v.at[w.index[k], f"ret_{int(falta[k])}"]
                if np.isnan(r):
                    comprou[k] = False
                else:
                    y[k] = (1 + juros(e1[k], int(ent[k]))) * (1 + r) - 1
            spy = w[f"f_ret_{H}"] - w[f"f_exc_{H}"]
            z = w.assign(logo=w[f"f_exc_{H}"], esperar=y - spy, diferenca=y - w[f"f_ret_{H}"], comprou=comprou)
            for per, k in self.periodos(z.gap_d):
                for f in (*FAIXAS, "todas"):
                    u = z[k & ((z.faixa == f) | (f == "todas"))]
                    m = {c: self.media(u, c, "g", H) for c in ("logo", "esperar", "diferenca")}
                    lin.append(dict(saida=H, periodo=per, faixa=f, eventos=len(u), parcela_que_comprou=u.comprou.mean(), comprar_logo=m["logo"]["valor"], esperar=m["esperar"]["valor"], diferenca=m["diferenca"]["valor"], **{c: m["diferenca"][c] for c in IC}))
        csv(pd.DataFrame(lin), "depois_esperar")

    def tipo_por_faixa(self) -> None:
        """Feito depois de ver os resultados do plano: o tipo de rompimento pesa quando a nota já é conhecida?"""
        a, r, lin = self.d[self.d.A == 1], self.em_risco(), []
        e = self.reteste.merge(a[["j", "t", "faixa"]], on=["j", "t"], how="left", validate="1:1")
        for f in (*FAIXAS, "todas"):
            for k in "BCDF":
                z = a[a[k].notna() & ((a.faixa == f) | (f == "todas"))]
                lin.append(self.dif(z, z[k] == 1, "exc_10", "t", comparacao="aprovado − reprovado", tipo=k, faixa=f))
            z = e[(e.faixa == f) | (f == "todas")]
            m = self.media(z, "dif", "t")
            lin.append(dict(comparacao="esperar o reteste − comprar logo", tipo="E", faixa=f, casos_1=int(z.comprou.sum()), casos_0=len(z), diferenca=m["valor"], **{k: m[k] for k in IC}))
            for k in "BC":                                          # só rompimentos do tipo, contra quem ainda não rompeu
                z = r[((r.A == 0) | (r[k] == 1)) & ((r.faixa == f) | (f == "todas"))]
                lin.append(self.dif(z, z.A == 1, "exc_10", "t", q="cel", comparacao="rompeu com o filtro − ainda não rompeu", tipo=k, faixa=f))
        csv(pd.DataFrame(lin), "depois_tipo_por_faixa")

    def sem_outro_evento(self) -> None:
        """Feito depois: o retorno de um prazo segue até o fim dele mesmo que a mesma ação tenha outro evento no caminho. Aqui ficam só os
        eventos sem outro dentro do prazo. Essa escolha olha o futuro: serve para ver se a diferença depende desses casos, não para estimar retorno."""
        lin = []
        for h in (20, 40, 60):
            z = self.x[self.x[f"f_exc_{h}"].notna()]
            lin += [self.alta_baixa(y, f"f_exc_{h}", "g", h=h, ate=h, recorte=nome, eventos=len(y)) for nome, y in (("todos", z), ("sem outro evento no prazo", z[z.janela >= h]))]
        csv(pd.DataFrame(lin), "depois_sem_outro_evento")

    # -------------------------------------------------------------- 5. checagens
    def checagens_depois(self) -> None:
        pri, r = self.p[self.p.regra == "A"], self.em_risco()
        w = self.x[(self.x.janela >= 20) & self.x.ate_A.notna()].assign(y=lambda z: (z.ate_A <= 20).astype(float))
        w["elegivel_g1"] = self.d[self.d.idade == 1].set_index("i").elegivel.reindex(w.index).fillna(False).astype(bool)
        ano = lambda t: np.array([a[:4] for a in self.es.p.datas[t]])
        cortes = [("todos", *(np.ones(len(z), bool) for z in (pri, r, w)))] + [(a, ano(pri.t) == a, ano(r.t) == a, ano(w.g) == a) for a in ("2023", "2024", "2025", "2026")]
        cortes += [("passa nos filtros do protocolo", pri.elegivel.to_numpy(), r.elegivel.to_numpy(), w.elegivel_g1.to_numpy()), ("não passa", ~pri.elegivel.to_numpy(), ~r.elegivel.to_numpy(), ~w.elegivel_g1.to_numpy())]
        lin = []
        for nome, k1, k2, k3 in cortes:
            lin += [self.alta_baixa(pri[k1], f"exc_{self.h}", "t", recorte=nome, teste="D1"), self.dif(r[k2], r.A[k2] == 1, "exc_10", "t", q="cel", recorte=nome, teste="D2"), self.alta_baixa(w[k3], "y", "g", recorte=nome, teste="D3")]
        lin += [self.alta_baixa(pri, f"exc_{h}", "t", recorte=f"prazo de {h} pregões", teste="D1") for h in (5, 20)]
        csv(pd.DataFrame(lin), "depois_checagens")
        base = pri.assign(liq=np.log10(pri.adv20), lidade=np.log(pri.idade), y=pri[f"exc_{self.h}"])
        csv(self.regredir(base, "t", (("só a nota", ["nota"]), ("com controles", ["nota", "gap", "liq", "atr_pct", "ret20_antes", "lidade", "desde_o_gap"]))), "depois_regressao")

    def regredir(self, base: pd.DataFrame, t: str, modelos: tuple) -> pd.DataFrame:
        """Regressões de ``y`` com efeito de trimestre: a nota em degraus de 0,5 e os controles em desvios-padrão."""
        lin = []
        for nome, cols in modelos:
            k = base.dropna(subset=["y", *cols])
            X = k[cols].to_numpy(float)
            esc = np.array([.5 if c == "nota" else X[:, a].std() for a, c in enumerate(cols)])
            R = self.s.regressao(k[t].to_numpy(), aparar(k.y.to_numpy()), (X - X.mean(0)) / esc, pd.factorize(k.q, sort=True)[0])
            lin += [dict(modelo=nome, variavel=c, unidade="+0,5 de nota" if c == "nota" else "+1 desvio-padrão", casos=len(k), **v) for c, v in zip(cols, R)]
        return pd.DataFrame(lin)

    def com_controles(self) -> None:
        """Feito depois: a nota separa ações parecidas nos 20 pregões seguintes? Além dos controles do plano entra, em cinco grupos, quanto
        faltava subir no fechamento do dia do gap para passar a maior máxima dos 20 pregões terminados nele."""
        p, w = self.es.p, self.x[(self.x.janela >= 20) & self.x.ate_A.notna()]
        g, j, Ca, Ha = w.g.to_numpy(), w.j.to_numpy(), p.C * p.M, p.H * p.M
        falta = np.array([Ha[a - 19:a + 1, b].max() for a, b in zip(g, j)]) / Ca[g, j] - 1
        grupo = pd.get_dummies(pd.qcut(falta, 5, labels=False), prefix="falta", dtype=float).iloc[:, 1:].set_index(w.index)
        w, cols = pd.concat([w.assign(liq=np.log10(w.adv20)), grupo], axis=1), ["nota", "gap", "liq", "atr_pct", "ret20_antes"]
        modelos = (("só a nota", ["nota"]), ("com controles", cols), ("com controles e o que faltava para romper", [*cols, *grupo]))
        medidas = {"rompeu em até 20 pregões": (w.ate_A <= 20).astype(float), "acima do SPY em 20 pregões": w.f_exc_20}
        csv(pd.concat([self.regredir(w.assign(y=y), "g", modelos).assign(medida=m) for m, y in medidas.items()]), "depois_com_controles")


def analise() -> None:
    a = Depois(ect.montar())
    a.d.to_parquet(DIAS, index=False)
    a.p.to_parquet(PRIMEIROS, index=False)
    a.x.reset_index(names="i").to_parquet(ect.PASTA / "eventos_depois.parquet", index=False)
    a.testes()
    a.comportamento()
    a.frequencia()
    a.por_regra()
    a.romper_ou_nao()
    a.espera()
    a.tipo_por_faixa()
    a.sem_outro_evento()
    a.checagens_depois()
    a.com_controles()


# ------------------------------------------------------------------ conferências
def embaralhar(n: int = 2000) -> None:
    """Troca as faixas de lugar dentro do trimestre, entre os primeiros rompimentos, e refaz D1."""
    pl, p = ect.plano(), pd.read_parquet(PRIMEIROS)
    d = p[(p.regra == "A") & (p.faixa != "média") & p.exc_10.notna()].sort_values("q", kind="stable")
    y, g, q, t = d.exc_10.to_numpy(), (d.faixa == "alta").to_numpy(), d.q.to_numpy(), d.t.to_numpy()
    rng, curto = np.random.default_rng(pl["inferencia"]["semente"]), Sorteios(Bloco("ect", int(t.min()), int(t.max())), pl["inferencia"]["bloco"], 1000, 1)
    falsos, ps = np.empty(n), []
    for i in range(n):
        gg = g[np.lexsort((rng.random(len(g)), q))]
        falsos[i] = Sorteios.ponto(y, gg, q)
        if i < 400:
            ps.append(curto.diferenca(t, y, gg, q)["p"])
    real = Sorteios.ponto(y, g, q)
    print(csv(pd.DataFrame([dict(teste="D1", diferenca_real=real, maior_embaralhada=np.abs(falsos).max(), embaralhamentos=n, p_embaralhamento=(1 + (np.abs(falsos) >= abs(real)).sum()) / (n + 1), alarme_falso_a_5pct=np.mean(np.array(ps) < .05))]), "depois_embaralhamento").T.to_string())


def refazer(n: int = 60, c: float = .001) -> None:
    """Primeiro rompimento e retorno de 10 pregões direto dos arquivos diários brutos, sem usar o painel, os indicadores nem o motor de eventos."""
    p = pd.read_parquet(PRIMEIROS)
    x = pd.read_parquet(ect.PASTA / "eventos_depois.parquet")
    arqs = sorted((BRUTOS / "diario").glob("*.parquet"))
    datas, tks = np.array([a.stem for a in arqs]), sorted({*x.tk, "SPY"})
    cols, mapa = ("abertura", "maxima", "fechamento"), {t: k for k, t in enumerate(tks)}
    X = {k: np.full((len(datas), len(tks)), np.nan) for k in cols}
    for k, a in enumerate(arqs):
        t = pq.read_table(a, columns=["ticker", *cols], filters=[("ticker", "in", tks)]).to_pandas()
        j = t.ticker.map(mapa).to_numpy(int)
        for z in cols:
            X[z][k, j] = t[z]
    sp = pd.concat([pd.read_parquet(BRUTOS / f"{a}.parquet")[["ticker", "execution_date", "split_from", "split_to"]] for a in ("splits", "splits_v1")]).drop_duplicates(["ticker", "execution_date"])
    dv = pd.read_parquet(BRUTOS / "dividendos.parquet")[["ticker", "ex_dividend_date", "cash_amount"]].drop_duplicates()
    M, D = np.ones((len(datas), len(tks))), np.zeros((len(datas), len(tks)))
    for r in sp[sp.ticker.isin(mapa)].itertuples():
        M[np.searchsorted(datas, r.execution_date):, mapa[r.ticker]] *= r.split_to / r.split_from
    for r in dv[dv.ticker.isin(mapa)].itertuples():
        k = np.searchsorted(datas, r.ex_dividend_date)
        if k < len(datas):
            D[k, mapa[r.ticker]] += r.cash_amount
    O, H, C, s = X["abertura"] * M, X["maxima"] * M, X["fechamento"] * M, mapa["SPY"]
    Dc = np.cumsum(D * np.vstack([np.ones((1, len(tks))), M[:-1]]), axis=0)
    lin = []
    for r in x.itertuples():
        j, prim, exc = mapa[r.tk], np.inf, np.nan
        for t in range(r.g + 1, r.g + r.janela + 1):
            h = H[t - 20:t, j]
            if not np.isnan(h).any() and C[t, j] > h.max() * (1 + 1e-9):
                prim = t - r.g
                if t + 11 < len(datas):
                    ret = ((1 - c) * O[t + 11, j] + Dc[t + 11, j] - Dc[t + 1, j]) / ((1 + c) * O[t + 1, j]) - 1
                    exc = ret - ((O[t + 11, s] + Dc[t + 11, s] - Dc[t + 1, s]) / O[t + 1, s] - 1)
                break
        lin.append((r.i, prim, exc))
    y = pd.DataFrame(lin, columns=["i", "ate", "exc"]).merge(x[["i", "tk", "gap_d", "ate_A"]], on="i").merge(p[p.regra == "A"][["i", "exc_10"]], on="i", how="left")
    y = y[y.ate_A.notna()]
    igual = y.ate == y.ate_A
    z = y[igual & y.exc_10.notna() & y.exc.notna()]
    e = (z.exc - z.exc_10).abs()
    print(csv(pd.DataFrame([dict(eventos=len(y), mesma_data=int(igual.sum()), data_diferente=int((~igual).sum()), retornos_refeitos=len(z), iguais_ate_0_01pp=int((e < 1e-4).sum()), diferentes=int((e >= 1e-4).sum()), maior_diferenca=e.max(),
                                 sem_preco=int((igual & y.exc_10.notna() & y.exc.isna()).sum()))]), "depois_refeito").T.to_string())
    print(y[~igual].to_string() if (~igual).sum() < 40 else (~igual).sum(), "\n", z[e >= 1e-4].to_string() if (e >= 1e-4).sum() < 40 else "")


if __name__ == "__main__":
    for etapa in sys.argv[1:]:
        dict(analise=analise, embaralhar=embaralhar, refazer=refazer)[etapa]()
