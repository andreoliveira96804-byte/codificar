"""Resultados do estudo das notas ECT, na ordem do plano congelado em ``config/estudo_ect.yaml``.

Eventos da mesma temporada de resultados andam juntos. Por isso (i) os grupos são comparados dentro do mesmo
trimestre e (ii) a incerteza vem de sorteios de blocos de datas, nunca de um teste que trate eventos como independentes.
"""
from __future__ import annotations

import dataclasses
import warnings

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import ect, eventos, sinais
from .caminhos import RESULTADOS
from .ect import FAIXAS, Estudo
from .protocolo import REGRAS, Bloco

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)
HS = list(range(1, 61))
EVENTOS = ect.PASTA / "eventos_com_resultados.parquet"             # uma linha por evento: fora do repositório
RETESTES, SINAIS = ect.PASTA / "retestes.parquet", ect.PASTA / "sinais_com_nota.parquet"


def csv(d: pd.DataFrame, nome: str) -> pd.DataFrame:
    f = RESULTADOS / "ect" / f"{nome}.csv"
    f.parent.mkdir(parents=True, exist_ok=True)
    d.round({c: 8 for c in d.select_dtypes("float")}).to_csv(f, index=False)
    return d


# ------------------------------------------------------------------ inferência
class Sorteios:
    """Quantas vezes cada pregão aparece em cada reamostragem por blocos móveis de datas."""

    def __init__(self, bl: Bloco, bloco: int, reps: int, semente: int, ic: float = .95):
        self.ini, self.n = bl.ini, bl.fim - bl.ini + 1
        idx = av.indices_blocos(self.n, bloco, reps, semente) + np.arange(reps)[:, None] * self.n
        self.W = np.bincount(idx.ravel(), minlength=reps * self.n).reshape(reps, self.n).astype(float)
        self.q = [(1 - ic) / 2, 1 - (1 - ic) / 2]

    def _resumo(self, hat: float, b: np.ndarray) -> dict:
        b = b[~np.isnan(b)]
        i = np.quantile(b, self.q)
        return dict(valor=float(hat), ic_inf=float(i[0]), ic_sup=float(i[1]), erro_padrao=float(b.std(ddof=1)),
                    p=float((1 + np.sum(np.abs(b - hat) >= abs(hat))) / (len(b) + 1)))

    def media(self, t: np.ndarray, y: np.ndarray) -> dict:
        ok = ~np.isnan(y)
        d = t[ok] - self.ini
        s, n = np.bincount(d, weights=y[ok], minlength=self.n), np.bincount(d, minlength=self.n).astype(float)
        with np.errstate(invalid="ignore", divide="ignore"):
            return self._resumo(y[ok].mean(), (self.W @ s) / (self.W @ n))

    def diferenca(self, t: np.ndarray, y: np.ndarray, g: np.ndarray, q: np.ndarray) -> dict:
        """Média de g=1 menos média de g=0 dentro de cada trimestre q, somadas com o peso da regressão com efeito de trimestre."""
        ok = ~np.isnan(y)
        t, y, g, q = t[ok] - self.ini, y[ok], g[ok].astype(bool), q[ok]
        k = np.isin(q, np.intersect1d(q[g], q[~g]))                 # trimestre sem um dos grupos tem peso zero em qualquer sorteio
        t, y, g, q = t[k], y[k], g[k], np.unique(q[k], return_inverse=True)[1]
        nq = int(q.max()) + 1

        def tab(k: np.ndarray, v: np.ndarray) -> np.ndarray:
            return np.bincount(t[k] * nq + q[k], weights=v[k], minlength=self.n * nq).reshape(self.n, nq)

        um = np.ones(len(y))
        M = [tab(g, um), tab(~g, um), tab(g, y), tab(~g, y)]

        def est(n1, n0, s1, s0):
            with np.errstate(invalid="ignore", divide="ignore"):
                w = np.nan_to_num(n1 * n0 / (n1 + n0))
                return np.where(w > 0, w * (s1 / n1 - s0 / n0), 0).sum(-1) / w.sum(-1)
        return self._resumo(est(*(m.sum(0) for m in M)), est(*(self.W @ m for m in M)))

    @staticmethod
    def ponto(y: np.ndarray, g: np.ndarray, q: np.ndarray) -> float:
        """Só a estimativa de ``diferenca``, sem sorteios. Ausente se faltar um dos grupos."""
        ok = ~np.isnan(y)
        y, g, q = y[ok], g[ok].astype(bool), q[ok]
        soma = lambda k, v=None: np.bincount(q[k], weights=None if v is None else v[k], minlength=int(q.max(initial=0)) + 1).astype(float)
        n1, n0 = soma(g), soma(~g)
        k = (n1 > 0) & (n0 > 0)
        w = n1[k] * n0[k] / (n1 + n0)[k]
        return float((w * (soma(g, y)[k] / n1[k] - soma(~g, y)[k] / n0[k])).sum() / w.sum()) if k.any() else np.nan

    def correlacao(self, t: np.ndarray, a: np.ndarray, b: np.ndarray, q: np.ndarray) -> dict:
        """Correlação de postos entre a e b: cada um vira sua posição dentro do trimestre, e as posições são correlacionadas."""
        ok = ~(np.isnan(a) | np.isnan(b))
        d = pd.DataFrame(dict(a=a[ok], b=b[ok], q=q[ok]))
        u, v = ((d.groupby("q")[c].rank(pct=True) - d.groupby("q")[c].rank(pct=True).groupby(d.q).transform("mean")).to_numpy() for c in "ab")
        s = [np.bincount(t[ok] - self.ini, weights=z, minlength=self.n) for z in (u * v, u * u, v * v)]
        c = lambda uv, uu, vv: uv / np.sqrt(uu * vv)
        with np.errstate(invalid="ignore", divide="ignore"):
            return self._resumo(c(*(z.sum() for z in s)), c(*(self.W @ z for z in s)))

    def regressao(self, t: np.ndarray, y: np.ndarray, X: np.ndarray, q: np.ndarray) -> list[dict]:
        """Mínimos quadrados com efeito de trimestre; um resumo por coluna de X."""
        D = np.zeros((len(y), int(q.max()) + 1))
        D[np.arange(len(y)), q] = 1
        Z = np.hstack([X, D])
        k, d = Z.shape[1], t - self.ini
        ZZ, Zy = np.zeros((self.n, k, k)), np.zeros((self.n, k))
        np.add.at(ZZ, d, Z[:, :, None] * Z[:, None, :])
        np.add.at(Zy, d, Z * y[:, None])
        ridge = 1e-9 * np.eye(k)
        res = lambda a, b: np.linalg.solve(a + ridge, b[..., None])[..., 0]
        hat = res(ZZ.sum(0), Zy.sum(0))
        boot = res((self.W @ ZZ.reshape(self.n, -1)).reshape(-1, k, k).astype(float), (self.W @ Zy).astype(float))
        return [self._resumo(hat[i], boot[:, i]) for i in range(X.shape[1])]


def aparar(y: np.ndarray, p: float = .01) -> np.ndarray:
    return np.clip(y, *np.nanquantile(y, [p, 1 - p]))


# ------------------------------------------------------------------ resultados por evento
def medir(es: Estudo) -> pd.DataFrame:
    """Retornos nos dois momentos de compra. ``h`` = na hora em que a nota foi liberada; ``f`` = abertura depois do fechamento de G."""
    x, c = es.ev.copy(), es.pl["resultado"]["custo_pb_por_lado"] / 1e4
    base, spyO, spyC = x[["j"]].assign(t=x.g), es.p.spy.O.to_numpy(), es.p.spy.C.to_numpy()
    f = eventos.avaliar(es.m, base, es.bl, HS, c, e=x.e1.to_numpy())
    h = eventos.avaliar(es.m, base, es.bl, HS, c, preco=x.p0.to_numpy(), e=x.e0.to_numpy())
    aj = spyO[x.e0] / x.spy0.to_numpy()                             # o SPY também é comprado na hora de uso, não na abertura
    col = {}
    for k in HS:
        col[f"f_ret_{k}"], col[f"f_exc_{k}"] = f[f"ret_{k}"].to_numpy(), f[f"exc_{k}"].to_numpy()
        col[f"h_ret_{k}"] = r = h[f"ret_{k}"].to_numpy()
        col[f"h_exc_{k}"] = r - ((1 + r - h[f"exc_{k}"].to_numpy()) * aj - 1)
    col["f_status_10"], col["h_status_10"], col["preco_f"] = f.status_10.to_numpy(), h.status_10.to_numpy(), f.preco_entrada.to_numpy()
    col["h_ret_0"] = r = (1 - c) * es.p.C[x.e0, x.j] / ((1 + c) * x.p0.to_numpy()) - 1
    col["h_exc_0"] = r - (spyC[x.e0] / x.spy0.to_numpy() - 1)
    # depois do dia do gap: primeiro fechamento acima da máxima de 20 pregões, e falha do rompimento
    Ca, tol = es.p.C * es.p.M, 1 + 1e-9
    with np.errstate(invalid="ignore"):
        rom = Ca > es.ind.R20 * tol
    n = np.full(len(x), np.nan)
    for i, (g, j) in enumerate(zip(x.g, x.j)):
        k = np.flatnonzero(rom[g + 1:g + 61, j])
        n[i] = k[0] + 1 if len(k) else np.inf
    col["pregoes_ate_romper"] = n
    s = pd.DataFrame(dict(t=x.g, j=x.j, R=es.ind.R20[x.g, x.j]))
    col["falhou_5"] = np.where(x.A == 1, eventos.falha_do_rompimento(es.m, s, es.bl), np.nan)
    return pd.concat([x, pd.DataFrame(col)], axis=1)


def politica_reteste(es: Estudo, x: pd.DataFrame) -> pd.DataFrame:
    """Regra E a partir do rompimento em G: esperar o reteste × comprar logo, com saída comum em G+11."""
    c, k = es.pl["resultado"]["custo_pb_por_lado"] / 1e4, x[(x.A == 1) & (x.e1 == x.g + 1)]
    A = np.zeros_like(es.p.listado)
    A[k.g, k.j] = True
    ind = dataclasses.replace(es.ind, A=A, elegivel=~np.isnan(es.p.C))
    r = sinais.retestes(es.p, ind, es.cfg, es.bl)
    _, _, det = eventos.e_contra_a(es.m, r, es.bl, eventos.Blocos(es.bl, es.cfg), es.cfg, c)
    ok = r.resultado == "comprado"
    v = eventos.avaliar(es.m, r.loc[ok, ["j"]].assign(t=r.u[ok]), es.bl, [10], c)
    r.loc[ok, "e_exc_10"], r.loc[ok, "e_ret_10"] = v.exc_10, v.ret_10
    r = r.merge(det[["j", "t", "ret_a", "ret_e", "dif"]], on=["j", "t"], how="left")
    return r.merge(x[["g", "j", "faixa", "trimestre", "tk"]].rename(columns={"g": "t"}), on=["t", "j"], how="left", validate="1:1")


# ------------------------------------------------------------------ tabelas
class Analise:
    def __init__(self, es: Estudo):
        self.es, self.pl = es, es.pl
        i = es.pl["inferencia"]
        novo = lambda b: Sorteios(es.bl, b, i["reamostragens"], i["semente"], i["ic"])
        self.s, self.s_longo = novo(i["bloco"]), novo(i["bloco_horizontes_longos"])
        self.x = medir(es)
        self.x["q"] = pd.Categorical(self.x.trimestre).codes
        self.r = politica_reteste(es, self.x)
        self.h = es.pl["resultado"]["principal"]

    def _s(self, h: int) -> Sorteios:
        return self.s if h <= 20 else self.s_longo

    def linha(self, g: pd.DataFrame, mom: str, h: int, **rot) -> dict:
        """Descrição de um grupo de eventos: retorno, retorno acima do SPY e incerteza."""
        y, z = g[f"{mom}_ret_{h}"].to_numpy(), g[f"{mom}_exc_{h}"].to_numpy()
        ok = ~np.isnan(y)
        if ok.sum() == 0:
            return dict(**rot, h=h, eventos=len(g), observados=0)
        i = self._s(h).media(g.g.to_numpy(), z) if ok.sum() > 1 else dict(ic_inf=np.nan, ic_sup=np.nan, erro_padrao=np.nan)
        return dict(**rot, h=h, eventos=len(g), observados=int(ok.sum()), retorno=y[ok].mean(), retorno_mediano=np.median(y[ok]), ganhou=(y[ok] > 0).mean(),
                    acima_spy=z[ok].mean(), ic_inf=i["ic_inf"], ic_sup=i["ic_sup"], erro_padrao=i["erro_padrao"], acima_spy_mediano=np.median(z[ok]), bateu_spy=(z[ok] > 0).mean(),
                    p5=np.quantile(y[ok], .05), p95=np.quantile(y[ok], .95))

    def contraste(self, d: pd.DataFrame, g: np.ndarray, col: str, t: str = "g", q: str = "q", **rot) -> dict:
        """Diferença dentro do trimestre, com as checagens de sinal que o plano exige."""
        y, tt, qq, g = d[col].to_numpy(float), d[t].to_numpy(), d[q].to_numpy(), np.asarray(g, bool)
        ok = ~np.isnan(y)
        n1, n0 = int((ok & g).sum()), int((ok & ~g).sum())
        out = dict(**rot, n_1=n1, n_0=n0, media_1=np.nanmean(y[g]) if n1 else np.nan, media_0=np.nanmean(y[~g]) if n0 else np.nan)
        if min(n1, n0) < self.pl["testes"]["minimo_por_grupo"]:
            return dict(**out, situacao="amostra insuficiente")
        r = self.s.diferenca(tt, y, g, qq)
        cedo = self.es.p.datas[tt] < "2025"
        dif = lambda k, v: self.s.ponto(v[k], g[k], qq[k])
        por_q = [y[ok & g & (qq == k)].mean() - y[ok & ~g & (qq == k)].mean() for k in np.unique(qq) if (ok & g & (qq == k)).sum() >= 3 and (ok & ~g & (qq == k)).sum() >= 3]
        return dict(**out, diferenca=r["valor"], ic_inf=r["ic_inf"], ic_sup=r["ic_sup"], erro_padrao=r["erro_padrao"], p=r["p"], dif_2023_2024=dif(cedo, y), dif_2025_2026=dif(~cedo, y),
                    dif_aparada=dif(ok, aparar(y)), trimestres_a_favor=int(np.sum(np.array(por_q) > 0)), trimestres=len(por_q), menor_efeito_visivel=2.8 * r["erro_padrao"], situacao="")

    @staticmethod
    def julgar(linhas: list[dict]) -> pd.DataFrame:
        """Holm na família e o critério de leitura registrado no plano."""
        d = pd.DataFrame(linhas)
        k = d.situacao == ""
        d.loc[k, "p_holm"] = av.holm(d.p[k].to_numpy())
        s = np.sign(d.diferenca)
        firme = (np.sign(d.dif_2023_2024) == s) & (np.sign(d.dif_2025_2026) == s) & (np.sign(d.dif_aparada) == s)
        d.loc[k, "situacao"] = np.where(d.p_holm[k] >= .05, "inconclusivo", np.where(firme[k], "evidência robusta", "indício"))
        return d

    # -------------------------------------------------------------- testes do plano
    def principais(self) -> pd.DataFrame:
        x, h = self.x, self.h
        ab, r = x[x.faixa != "média"], x[x.A.notna()]
        rab = ab[ab.A == 1]
        return csv(self.julgar([
            self.contraste(ab, ab.faixa == "alta", f"h_exc_{h}", teste="P1", pergunta="nota alta − nota baixa, todos os eventos, compra na hora"),
            self.contraste(r, r.A == 1, f"f_exc_{h}", teste="P2", pergunta="rompeu − não rompeu no dia do gap, compra na abertura seguinte"),
            self.contraste(rab, rab.faixa == "alta", f"f_exc_{h}", teste="P3", pergunta="nota alta − nota baixa entre os que romperam, compra na abertura seguinte")]), "testes_principais")

    def tipos(self) -> pd.DataFrame:
        a, out = self.x[self.x.A == 1], []
        for r in "BCDF":
            k = a[a[r].notna()]
            out.append(self.contraste(k, k[r] == 1, f"f_exc_{self.h}", teste=r, pergunta="aprovados − reprovados pelo filtro, entre os que romperam no dia do gap"))
        e = self.r[self.r.dif.notna()]
        i, y, t = self.s.media(e.t.to_numpy(), e.dif.to_numpy()), e.dif.to_numpy(), e.t.to_numpy()
        cedo, pq_ = self.es.p.datas[t] < "2025", e.groupby("trimestre").dif.mean()
        out.append(dict(teste="E", pergunta="esperar o reteste − comprar logo, mesma saída", n_1=len(e), n_0=len(e), media_1=e.ret_e.mean(), media_0=e.ret_a.mean(), diferenca=i["valor"],
                        ic_inf=i["ic_inf"], ic_sup=i["ic_sup"], erro_padrao=i["erro_padrao"], p=i["p"], dif_2023_2024=y[cedo].mean(), dif_2025_2026=y[~cedo].mean(), dif_aparada=aparar(y).mean(),
                        trimestres_a_favor=int((pq_ > 0).sum()), trimestres=len(pq_), menor_efeito_visivel=2.8 * i["erro_padrao"], situacao=""))
        return csv(self.julgar(out), "testes_tipos")

    def comportamento(self) -> None:
        x, lin, hs = self.x, [], self.pl["resultado"]["horizontes"]
        grupos = [("todas", x)] + [(f, x[x.faixa == f]) for f in FAIXAS]
        for mom in ("h", "f"):
            for nome, g in grupos:
                lin += [self.linha(g, mom, h, momento={"h": "na hora", "f": "após o fechamento"}[mom], faixa=nome) for h in ([0] if mom == "h" else []) + hs]
        csv(pd.DataFrame(lin), "comportamento_por_faixa")
        k = np.digitize(x.nota, self.pl["eventos"]["cortes_dos_degraus"])
        lin = []
        for i in range(k.max() + 1):
            g = x[k == i]
            for mom in ("h", "f"):
                lin += [self.linha(g, mom, h, momento=mom, degrau=i, nota_min=g.nota.min(), nota_max=g.nota.max(), nota_media=g.nota.mean()) for h in (10, 20, 60)]
        csv(pd.DataFrame(lin), "comportamento_por_degrau")
        # trajetória média, só com eventos que têm os 60 pregões
        c = x[x.f_exc_60.notna()]
        lin = []
        for nome, g in [("todas", c)] + [(f, c[c.faixa == f]) for f in FAIXAS]:
            for rom, q in (("todos", g), ("rompeu", g[g.A == 1]), ("não rompeu", g[g.A == 0])):
                lin += [dict(faixa=nome, grupo=rom, h=h, eventos=len(q), acima_spy=q[f"f_exc_{h}"].mean(), mediana=q[f"f_exc_{h}"].median()) for h in HS]
        csv(pd.DataFrame(lin), "trajetoria")

    def rompimentos(self) -> None:
        x, h = self.x, self.h
        lin = []
        for nome, g in [("todas", x)] + [(f, x[x.faixa == f]) for f in FAIXAS]:
            a, n = g[g.A == 1], g[(g.A == 0) & (g.g + 60 < self.es.p.T)]
            r = self.r if nome == "todas" else self.r[self.r.faixa == nome]
            q = r.resultado.replace(dict(cancelado_minima="cancelado", cancelado_fechamento="cancelado")).value_counts(normalize=True)
            lin.append(dict(faixa=nome, eventos=len(g), rompeu=g.A.mean(), **{f"{k}_entre_rompidos": a[k].mean() for k in "BCDF"}, **{f"n_{k}": int((g[k] == 1).sum()) for k in "ABCDF"},
                            falhou_em_5=a.falhou_5.mean(), sem_romper_com_60_pregoes=len(n), **{f"rompeu_depois_{k}": (n.pregoes_ate_romper <= k).mean() for k in (5, 10, 20, 60)},
                            reteste_confirmado=q.get("comprado", 0.0), reteste_cancelado=q.get("cancelado", 0.0), reteste_expirado=q.get("expirado", 0.0), retestes=len(r)))
        csv(pd.DataFrame(lin), "rompimentos_frequencia")
        tipos = [("não rompeu", x.A == 0), ("rompeu (A)", x.A == 1), ("B", x.B == 1), ("C", x.C == 1), ("D", x.D == 1), ("F", x.F == 1)]
        lin, fmt = [], []
        for f in ("todas", *FAIXAS):
            k = np.ones(len(x), bool) if f == "todas" else (x.faixa == f).to_numpy()
            for nome, m in tipos:
                lin += [self.linha(x[k & m.to_numpy()], "f", hh, tipo=nome, faixa=f) for hh in (h, 20, 60)]
            for nome in ("abriu acima e segurou", "abriu acima e devolveu", "rompeu durante o dia", "não rompeu"):
                fmt.append(self.linha(x[k & (x.formato == nome).to_numpy()], "f", h, formato=nome, faixa=f))
            e = self.r[self.r.e_exc_10.notna() & ((self.r.faixa == f) | (f == "todas"))]
            i = self.s.media(e.t.to_numpy(), e.e_exc_10.to_numpy())
            lin.append(dict(tipo="E", faixa=f, h=10, eventos=len(e), observados=len(e), retorno=e.e_ret_10.mean(), retorno_mediano=e.e_ret_10.median(), ganhou=(e.e_ret_10 > 0).mean(), acima_spy=e.e_exc_10.mean(),
                            ic_inf=i["ic_inf"], ic_sup=i["ic_sup"], erro_padrao=i["erro_padrao"], acima_spy_mediano=e.e_exc_10.median(), bateu_spy=(e.e_exc_10 > 0).mean(), p5=e.e_ret_10.quantile(.05), p95=e.e_ret_10.quantile(.95)))
        csv(pd.DataFrame(lin), "rompimentos_por_tipo_e_faixa")
        csv(pd.DataFrame(fmt), "rompimentos_por_formato")
        lin = []                                                    # checagem feita depois: os dois efeitos, um dentro do outro
        for rom, nome in ((1, "rompeu"), (0, "não rompeu")):
            z = x[(x.faixa != "média") & (x.A == rom)]
            lin.append(self.contraste(z, z.faixa == "alta", f"f_exc_{h}", dentro_de=nome, comparacao="nota alta − nota baixa"))
        for f in FAIXAS:
            z = x[(x.faixa == f) & x.A.notna()]
            lin.append(self.contraste(z, z.A == 1, f"f_exc_{h}", dentro_de=f"nota {f}", comparacao="rompeu − não rompeu"))
        csv(pd.DataFrame(lin), "rompimento_e_nota")
        r = self.r[self.r.dif.notna()]
        csv(pd.concat([r.assign(faixa="todas"), r]).groupby("faixa").agg(rompimentos=("dif", "size"), comprar_logo=("ret_a", "mean"), esperar_reteste=("ret_e", "mean"), diferenca=("dif", "mean")).reset_index(), "reteste_por_faixa")

    def regras_por_nota(self) -> pd.DataFrame:
        """As seis regras do protocolo, com os filtros dele, separadas pela nota que valia na data do sinal."""
        es, x = self.es, self.x
        s, _ = sinais.tabela(es.p, es.ind, es.cfg, es.bl)
        s = eventos.avaliar(es.m, s, es.bl, [10, 20], es.pl["resultado"]["custo_pb_por_lado"] / 1e4)
        i = ect.vigencia(es)[s.t, s.j]
        i = np.where((i >= 0) & (s.t_rompimento.to_numpy() < x.g.to_numpy()[i]), -1, i)
        s["evento"], s["faixa"] = i, np.where(i >= 0, x.faixa.to_numpy()[i], "sem nota")
        s["q"] = pd.Categorical([str(pd.Period(d, "Q")) for d in es.p.datas[s.t]]).codes
        s["no_dia_do_gap"] = (i >= 0) & (s.t.to_numpy() == x.g.to_numpy()[i])
        s["nota"] = np.where(i >= 0, x.nota.to_numpy()[i], np.nan)
        s[i >= 0].to_parquet(SINAIS, index=False)
        lin, con, dat, dep, per = [], [], [], [], []
        recente = es.p.datas[s.t.to_numpy()] >= "2025"
        for r in REGRAS:
            g = s[s.regra == r]
            for f in ("sem nota", "com nota", *FAIXAS):
                k = g[g.evento >= 0] if f == "com nota" else g[g.faixa == f]
                for h in (10, 20):
                    y, z = k[f"ret_{h}"].to_numpy(), k[f"exc_{h}"].to_numpy()
                    ok = ~np.isnan(y)
                    b = self.s.media(k.t.to_numpy(), z)
                    lin.append(dict(regra=r, faixa=f, h=h, sinais=len(k), no_dia_do_gap=int(k.no_dia_do_gap.sum()), eventos=int(k.evento[k.evento >= 0].nunique()), observados=int(ok.sum()), retorno=y[ok].mean(),
                                    ganhou=(y[ok] > 0).mean(), acima_spy=z[ok].mean(), ic_inf=b["ic_inf"], ic_sup=b["ic_sup"], acima_spy_mediano=np.median(z[ok]), bateu_spy=(z[ok] > 0).mean()))
            for nome, k in (("2023–2024", ~recente), ("2025–2026", recente)):      # checagem feita depois
                for f in FAIXAS:
                    y = s[k & (s.regra == r) & (s.faixa == f)]
                    y = y[y.exc_10.notna()]
                    b = self.s.media(y.t.to_numpy(), y.exc_10.to_numpy()) if len(y) >= 50 else dict(valor=y.exc_10.mean(), ic_inf=np.nan, ic_sup=np.nan, p=np.nan)
                    per.append(dict(regra=r, periodo=nome, faixa=f, observados=len(y), acima_spy=b["valor"], ic_inf=b["ic_inf"], ic_sup=b["ic_sup"], p=b["p"]))
            ab = g[g.faixa.isin(["alta", "baixa"])]
            con.append(self.contraste(ab, ab.faixa == "alta", "exc_10", t="t", teste=r, pergunta="sinais com nota vigente: alta − baixa"))
            z = ab[~ab.no_dia_do_gap]                                # checagem feita depois: sem os sinais do próprio dia do gap
            dep.append(self.contraste(z, z.faixa == "alta", "exc_10", t="t", teste=r, pergunta="só sinais depois do dia do gap: alta − baixa"))
            for f in ("com nota", *FAIXAS):                          # mesmas datas: com nota × ações sem nota
                k = g[g.evento >= 0] if f == "com nota" else g[g.faixa == f]
                m = pd.concat([k.groupby("t").exc_10.mean().rename("a"), g[g.evento < 0].groupby("t").exc_10.mean().rename("b")], axis=1).dropna()
                b = self.s.media(m.index.to_numpy(), (m.a - m.b).to_numpy())
                dat.append(dict(regra=r, faixa=f, datas=len(m), com_nota=m.a.mean(), sem_nota=m.b.mean(), diferenca=b["valor"], ic_inf=b["ic_inf"], ic_sup=b["ic_sup"], p=b["p"]))
        csv(pd.DataFrame(lin), "regras_por_nota")
        csv(pd.DataFrame(dat), "regras_mesma_data_contra_sem_nota")
        csv(pd.DataFrame(dep), "regras_depois_do_dia_do_gap")
        csv(pd.DataFrame(per), "regras_por_nota_e_periodo")
        return csv(self.julgar(con), "testes_regras_por_nota")

    # -------------------------------------------------------------- checagens
    def checagens(self) -> None:
        x, h = self.x, self.h
        ab = x[x.faixa != "média"]
        rec = [("todos", ab, x)] + [(f"ano {a}", ab[ab.gap_d.str[:4] == a], x[x.gap_d.str[:4] == a]) for a in ("2023", "2024", "2025", "2026")]
        rec += [("passa na liquidez do protocolo", ab[ab.elegivel], x[x.elegivel]), ("não passa", ab[~ab.elegivel], x[~x.elegivel])] + [(f"call: {k}", ab[ab.horario == k], x[x.horario == k]) for k in ("véspera", "manhã", "durante o pregão")]
        lin = []
        for nome, d, t in rec:
            for rot, z, g, col in (("P1", d, d.faixa == "alta", f"h_exc_{h}"), ("P1 após o fechamento", d, d.faixa == "alta", f"f_exc_{h}"), ("P2", t[t.A.notna()], t.A[t.A.notna()] == 1, f"f_exc_{h}"),
                                   ("P3", d[d.A == 1], d.faixa[d.A == 1] == "alta", f"f_exc_{h}")):
                lin.append(self.contraste(z, g, col, recorte=nome, teste=rot))
        for hh in (1, 3, 5, 20):
            for rot, z, g, m in (("P1", ab, ab.faixa == "alta", "h"), ("P2", x[x.A.notna()], x.A[x.A.notna()] == 1, "f"), ("P3", ab[ab.A == 1], ab.faixa[ab.A == 1] == "alta", "f")):
                lin.append(self.contraste(z, g, f"{m}_exc_{hh}", recorte=f"prazo de {hh} pregões", teste=rot))
        s, self.s = self.s, self.s_longo
        for hh in (40, 60):
            for rot, z, g, m in (("P1", ab, ab.faixa == "alta", "h"), ("P2", x[x.A.notna()], x.A[x.A.notna()] == 1, "f"), ("P3", ab[ab.A == 1], ab.faixa[ab.A == 1] == "alta", "f")):
                lin.append(self.contraste(z, g, f"{m}_exc_{hh}", recorte=f"prazo de {hh} pregões", teste=rot))
        self.s = s
        csv(pd.DataFrame(lin), "checagens_recortes")
        # regressão com controles
        lin = []
        for mom, nome in (("h", "na hora"), ("f", "após o fechamento")):
            for hh in (10, 20):
                d = x.assign(liq=np.log10(x.adv20), y=x[f"{mom}_exc_{hh}"])
                for conj, cols in (("só a nota", ["nota"]), ("com controles", ["nota", "gap", "liq", "atr_pct", "ret20_antes"]), ("com controles e rompimento", ["nota", "gap", "liq", "atr_pct", "ret20_antes", "A"])):
                    if conj.endswith("rompimento") and mom == "h":
                        continue                                    # o rompimento só é conhecido no fechamento
                    k = d.dropna(subset=["y", *cols])
                    X = k[cols].to_numpy(float)
                    esc = np.array([.5 if c == "nota" else 1.0 if c == "A" else X[:, i].std() for i, c in enumerate(cols)])
                    R = self.s.regressao(k.g.to_numpy(), aparar(k.y.to_numpy()), (X - X.mean(0)) / esc, pd.Categorical(k.trimestre).codes.astype(int))
                    lin += [dict(momento=nome, h=hh, modelo=conj, variavel=c, unidade="+0,5 de nota" if c == "nota" else "rompeu" if c == "A" else "+1 desvio-padrão", eventos=len(k), **r) for c, r in zip(cols, R)]
        csv(pd.DataFrame(lin), "checagens_regressao")
        # correlação de postos dentro do trimestre
        lin = []
        for mom in ("h", "f"):
            for hh in (1, 5, 10, 20, 40, 60):
                d = x.dropna(subset=[f"{mom}_exc_{hh}"])
                ic = d.groupby("trimestre").apply(lambda z: z.nota.corr(z[f"{mom}_exc_{hh}"], method="spearman"), include_groups=False).dropna()
                lin.append(dict(momento=mom, h=hh, eventos=len(d), trimestres=len(ic), correlacao_media=ic.mean(), t=ic.mean() / (ic.std(ddof=1) / np.sqrt(len(ic))), trimestres_positivos=int((ic > 0).sum())))
        csv(pd.DataFrame(lin), "checagens_correlacao")
        # nota com nomes escondidos
        k, lin = x[x.nota_cega.notna()], []
        for col in ("nota", "nota_cega"):
            for mom in ("h", "f"):
                for hh in (10, 20):
                    y = k[f"{mom}_exc_{hh}"].to_numpy()
                    a, b = k[col] >= .5, k[col] <= .1
                    lin.append(dict(nota_usada=col, momento=mom, h=hh, eventos=len(k), correlacao=k[col].corr(k[f"{mom}_exc_{hh}"], method="spearman"), altas=int(a.sum()), baixas=int(b.sum()),
                                    media_altas=np.nanmean(y[a]), media_baixas=np.nanmean(y[b]), diferenca=np.nanmean(y[a]) - np.nanmean(y[b])))
        csv(pd.DataFrame(lin), "checagens_nota_escondida")
        q = x.groupby(["trimestre", "faixa"]).agg(eventos=("nota", "size"), na_hora=(f"h_exc_{h}", "mean"), apos=(f"f_exc_{h}", "mean"), rompeu=("A", "mean")).reset_index()
        csv(q, "por_trimestre")


def rodar() -> Analise:
    a = Analise(ect.montar())
    a.x.to_parquet(EVENTOS, index=False)
    a.r.to_parquet(RETESTES, index=False)
    print(a.principais().to_string())
    print(a.tipos().to_string())
    a.comportamento()
    a.rompimentos()
    print(a.regras_por_nota().to_string())
    a.checagens()
    return a


if __name__ == "__main__":
    rodar()
