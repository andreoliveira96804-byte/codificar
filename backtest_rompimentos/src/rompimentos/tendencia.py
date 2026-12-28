"""Rompimentos em ações fortes do mercado inteiro e a relação do canal de Keltner com a continuidade. Plano: ``config/estudo_tendencia.yaml``."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numba import njit, prange

from . import avaliacao as av
from . import ect, ect_entradas, eventos, keltner, painel, protocolo, sinais, terminais
from .caminhos import RESULTADOS
from .carteira import Mercado
from .ect_analise import Sorteios
from .protocolo import Bloco

PRAZO, LINHA, STOP, STOP_ABERTURA, TERMINAL, ABERTA = 0, 1, 2, 3, 7, 9
HS, IC = [5, 10, 20, 40, 60], ("ic_inf", "ic_sup", "erro_padrao", "p")
FORTE = "forte (tendência e +50%)"


@dataclass
class Base:
    p: painel.Painel
    ind: sinais.Indicadores
    m: Mercado
    bl: Bloco

    def __post_init__(self):
        p = self.p
        k = ect_entradas.keltner_diario(self, np.arange(p.N), keltner.Canal())
        self.A = {n: getattr(p, n) * p.M for n in "OHLC"}
        self.marca = self.m.C_marca * p.M
        C = self.A["C"]
        self.vol = self.ind.RVOL
        self.maxima = pd.DataFrame(self.A["H"]).rolling(20).max().shift(1).to_numpy()
        self.r126 = np.full_like(C, np.nan)
        self.r126[126:] = C[126:] / C[:-126] - 1
        with np.errstate(invalid="ignore", divide="ignore"):
            self.dist = (C - k["base"]) / k["atr"]
            self.tend = (C > pd.DataFrame(C).rolling(50).mean().to_numpy()) & (C > pd.DataFrame(C).rolling(200).mean().to_numpy()) & self.ind.elegivel
            self.forte = self.tend & (self.r126 >= .5)
            self.romp = (C > self.maxima) & self.ind.elegivel
        r = pd.DataFrame((C > self.maxima).astype(float))
        self.novo = self.romp & (r.rolling(10).sum().shift(1).to_numpy() == 0)
        c = pd.DataFrame(C)
        self.ema = c.ewm(span=40, adjust=False, ignore_na=True).mean().where(c.notna()).to_numpy()
        self.D, self.spyD = eventos.proventos_acumulados(self.m, .001), np.cumsum(p.spy.D.to_numpy())

    def sinais(self, onde: np.ndarray) -> pd.DataFrame:
        q = onde.copy()
        q[: self.bl.ini], q[self.p.T - 1:] = False, False
        t, j = np.nonzero(q)
        ok = ~np.isnan(self.p.O[t + 1, j])
        t, j = t[ok], j[ok]
        return pd.DataFrame(dict(t=t, j=j, dist=self.dist[t, j], r126=self.r126[t, j], kelt=self.dist[t, j] > 2, vol=self.vol[t, j], novo=self.novo[t, j]))


def montar() -> Base:
    p = painel.carregar()
    terminais.aplicar(p)
    ind = sinais.calcular(p, protocolo.ler())
    return Base(p, ind, Mercado(p, ind, np.zeros(p.T)), Bloco("tendencia", int(np.searchsorted(p.datas, "2023-01-01")), p.T - 1))


@njit(cache=True, parallel=True)
def _vender(e, j, O, L, C, marca, ema, ultima, stop, prazo, usa_ema):
    n, T = len(e), len(O)
    x, kx, px, mot = np.zeros(n, np.int64), np.zeros(n, np.int64), np.zeros(n), np.zeros(n, np.int64)
    for q in prange(n):
        a, b, vende = e[q], j[q], False
        s = O[a, b] * (1 - stop)
        x[q], kx[q], px[q], mot[q] = T - 1, 1, marca[T - 1, b], ABERTA
        for z in range(a, T):
            o = O[z, b]
            if z > ultima[b]:
                x[q], kx[q], px[q], mot[q] = z, 0, marca[z, b], TERMINAL
            elif np.isnan(o):
                continue
            elif z > a and vende:
                x[q], kx[q], px[q], mot[q] = z, 0, o, LINHA
            elif z > a and prazo > 0 and z >= a + prazo:
                x[q], kx[q], px[q], mot[q] = z, 0, o, PRAZO
            elif z > a and o <= s:
                x[q], kx[q], px[q], mot[q] = z, 0, o, STOP_ABERTURA
            elif L[z, b] <= s:
                x[q], kx[q], px[q], mot[q] = z, 2, s, STOP
            else:
                vende = usa_ema and C[z, b] < ema[z, b]
                continue
            break
    return x, kx, px, mot


def operar(b: Base, s: pd.DataFrame, stop: float = .08, prazo: int = 0, media: bool = True, c: float = .001) -> pd.DataFrame:
    """Uma operação por sinal. kx: 0 abertura, 1 fechamento, 2 stop em hora desconhecida."""
    e, j, sp = s.t.to_numpy() + 1, s.j.to_numpy(), b.p.spy
    x, kx, px, mot = _vender(e, j, b.A["O"], b.A["L"], b.A["C"], b.marca, b.ema, b.m.ultima, stop, prazo, media)
    pe, O, C = b.A["O"][e, j], sp.O.to_numpy(), sp.C.to_numpy()
    fim = np.choose(kx, [O[x], C[x], (O[x] + C[x]) / 2])
    ret = ((1 - np.where(mot == TERMINAL, 0, c)) * px + b.D[x, j] - b.D[e, j]) / (pe * (1 + c)) - 1
    spy = (fim + b.spyD[x] - b.spyD[e]) / O[e] - 1
    return s.assign(e=e, x=x, kx=kx, motivo=mot, pe=pe, ret=ret, spy=spy, R=ret / stop, R_spy=(ret - spy) / stop, dias=x - e)


def uma_por_vez(o: pd.DataFrame) -> pd.DataFrame:
    """Só aceita sinal novo da mesma ação depois do pregão em que a posição anterior foi vendida."""
    o, livre, fica = o.sort_values(["j", "t"]), {}, []
    for j, e, x in zip(o.j, o.e, o.x):
        fica.append(e > livre.get(j, -1))
        if fica[-1]:
            livre[j] = x
    return o[fica].sort_values(["t", "j"], ignore_index=True)


@njit(cache=True)
def _continua(e, j, O, H, L, ultima, alvo, dias):
    """1 se subiu ``alvo`` antes de cair ``alvo``; 0 se caiu antes ou nenhum dos dois; vazio se os dados acabam sem resposta."""
    out = np.zeros(len(e))
    for q in range(len(e)):
        a, b = e[q], j[q]
        cima, baixo = O[a, b] * (1 + alvo), O[a, b] * (1 - alvo)
        for z in range(a, a + dias):
            if z >= len(O):
                out[q] = np.nan
                break
            if z > ultima[b]:
                break
            if np.isnan(O[z, b]):
                continue
            if O[z, b] <= baixo:
                break
            if O[z, b] >= cima:
                out[q] = 1
                break
            if L[z, b] <= baixo:
                break
            if H[z, b] >= cima:
                out[q] = 1
                break
    return out


@njit(cache=True)
def _conta(e, x, kx, j, ret, pe, ordem, marca, ini, risco, teto):
    """Uma conta. ``ordem``: sinais em ordem de pregão da compra e de prioridade."""
    T = len(marca)
    val, ab = np.zeros(len(e)), np.zeros(len(e), np.bool_)
    curva, inv = np.zeros(T - ini), np.zeros(T - ini)
    tem = np.zeros(marca.shape[1], np.bool_)
    cash = eq = 1.0
    q0 = n = 0
    vivos = [0 for _ in range(0)]
    for t in range(ini, T):
        eq0 = eq
        for r in vivos:
            if x[r] == t and kx[r] == 0:
                cash += val[r] * (1 + ret[r])
                ab[r], tem[j[r]] = False, False
        while q0 < len(ordem) and e[ordem[q0]] <= t:
            r = ordem[q0]
            q0 += 1
            v = min(risco * eq0, teto * eq0, cash)
            if e[r] < t or tem[j[r]] or v < .002 * eq0:
                continue
            cash -= v
            val[r], ab[r], tem[j[r]] = v, True, True
            vivos.append(r)
            n += 1
        soma = 0.0
        for r in vivos:
            if ab[r]:
                if x[r] == t:
                    cash += val[r] * (1 + ret[r])
                    ab[r], tem[j[r]] = False, False
                else:
                    soma += val[r] * marca[t, j[r]] / pe[r]
        vivos = [r for r in vivos if ab[r]]
        eq = cash + soma
        curva[t - ini], inv[t - ini] = eq, soma / eq
    return curva, inv.mean(), n


def conta(b: Base, o: pd.DataFrame, prioridade: np.ndarray, stop: float = .08) -> dict:
    a = np.lexsort((-prioridade, o.e.to_numpy()))
    c, inv, n = _conta(*(o[k].to_numpy() for k in ("e", "x", "kx", "j", "ret", "pe")), a, b.marca, b.bl.ini, .005 / stop, .25)
    return dict(final=c[-1], queda=(c / np.maximum.accumulate(np.r_[1, c])[1:] - 1).min(), investido=inv, compras=n, curva=c)


# ------------------------------------------------------------------ análise
def inclinacao(S: Sorteios, t: np.ndarray, y: np.ndarray, x: np.ndarray, q: np.ndarray) -> dict:
    ok = ~np.isnan(y) & ~np.isnan(x)
    d = pd.DataFrame(dict(y=y[ok], x=x[ok], q=q[ok]))
    d[["y", "x"]] -= d.groupby("q")[["y", "x"]].transform("mean")
    k = t[ok] - S.ini
    a, c = (np.bincount(k, weights=v, minlength=S.n) for v in (d.x * d.y, d.x * d.x))
    return S._resumo(a.sum() / c.sum(), (S.W @ a) / (S.W @ c))


def analisar() -> None:
    ect.plano("estudo_tendencia")
    b = montar()
    S, D = Sorteios(b.bl, 60, 10_000, 42), b.p.datas
    tri = pd.Categorical(pd.PeriodIndex(D, freq="Q").astype(str)).codes.astype(int)
    grava = lambda d, n: (d.to_csv(RESULTADOS / f"tendencia_{n}.csv", index=False), print("\n==", n, "\n", d.round(4).to_string(index=False)))
    cedo_ = lambda t: D[t] < "2025"

    def medido(s):
        s = eventos.avaliar(b.m, s, b.bl, HS, .001)
        s["sobe"] = _continua(s.t.to_numpy() + 1, s.j.to_numpy(), b.A["O"], b.A["H"], b.A["L"], b.m.ultima, .08, 40)
        return s

    tudo = medido(b.sinais(b.forte)).assign(romp=lambda d: b.romp[d.t, d.j])
    r = tudo[tudo.romp].reset_index(drop=True)
    print("dias fortes", len(tudo), "rompimentos", len(r), "ações", r.j.nunique(), "novos", int(r.novo.sum()), "com keltner", r.kelt.mean())
    lin = [dict(grupo=n, n=len(z), acoes=z.j.nunique(), **{f"exc_{h}": z[f"exc_{h}"].mean() for h in HS}, mediana_20=z.exc_20.median(), bate_spy_20=(z.exc_20.dropna() > 0).mean(), sobe_8_antes=z.sobe.mean())
           for n, z in (("forte, sem rompimento", tudo[~tudo.romp]), ("rompimento", r), ("  com keltner", r[r.kelt]), ("  sem keltner", r[~r.kelt]), ("novo rompimento", r[r.novo]), ("  novo com keltner", r[r.novo & r.kelt]), ("  novo sem keltner", r[r.novo & ~r.kelt]))]
    grava(pd.DataFrame(lin), "grupos")
    r["faixa"] = pd.qcut(r.dist, 5, labels=False)
    grava(r.groupby("faixa").agg(de=("dist", "min"), ate=("dist", "max"), n=("dist", "size"), exc_5=("exc_5", "mean"), exc_20=("exc_20", "mean"), mediana_20=("exc_20", "median"), exc_60=("exc_60", "mean"), sobe=("sobe", "mean")).reset_index(), "faixas_da_distancia")

    testes = []
    def testa(nome, f, d):
        k = cedo_(d.t.to_numpy())
        testes.append(dict(teste=nome, n=len(d), **f(d), cedo=f(d[k])["valor"], recente=f(d[~k])["valor"]))
    g = lambda col, gr, q: lambda d: S.diferenca(d.t.to_numpy(), d[col].to_numpy(), d[gr].to_numpy(), q[d.t.to_numpy()])
    testa("T1", g("exc_20", "romp", np.arange(len(D))), tudo)
    for n, z in (("", r), (" (novos)", r[r.novo])):
        testa("T2" + n, g("exc_20", "kelt", tri), z)
        testa("T3" + n, lambda d: inclinacao(S, d.t.to_numpy(), d.exc_20.to_numpy(), d.dist.to_numpy(), tri[d.t.to_numpy()]), z)
        testa("T4" + n, g("sobe", "kelt", tri), z)

    ent = {"rompimento": r, "com keltner": r[r.kelt], "sem keltner": r[~r.kelt], "com volume 2x": r[r.vol >= 2], "novo rompimento": r[r.novo], "todo dia forte (sem esperar)": tudo,
           "escada: sem filtro": b.sinais(b.romp), "escada: só tendência": b.sinais(b.romp & b.tend)}
    saidas = {"stop 8%, EMA 40": dict(), "stop 8%, 20 pregões": dict(prazo=20, media=False), "stop 15%, 20 pregões": dict(stop=.15, prazo=20, media=False), "stop 15%, EMA 40": dict(stop=.15)}
    lin, contas, curvas = [], [], {}
    for n, s in ent.items():
        s = s[["t", "j", "dist", "r126"]].reset_index(drop=True)
        for v, k in saidas.items():
            todas = operar(b, s, **k)
            o = uma_por_vez(todas)
            R, k5 = np.sort(o.R.to_numpy()), cedo_(o.t.to_numpy())
            a, sp, st = S.media(o.t.to_numpy(), o.R.to_numpy()), S.media(o.t.to_numpy(), o.R_spy.to_numpy()), k.get("stop", .08)
            c25 = uma_por_vez(operar(b, s, c=.0025, **k)).R.mean()
            ano = o.R.groupby(pd.Series(D[o.t]).str[:4].to_numpy()).mean().to_dict()
            lin.append(dict(entrada=n, saida=v, n=len(o), R=a["valor"], ic_inf=a["ic_inf"], ic_sup=a["ic_sup"], R_spy=sp["valor"], spy_inf=sp["ic_inf"], spy_sup=sp["ic_sup"], p_spy=sp["p"], R_25pb=c25, mediana=np.median(R), sem_1pct=R[: int(len(R) * .99)].mean(),
                            maior=R[-1], pior=R[0], ganhou=(R > 0).mean(), stopou=o.motivo.isin([STOP, STOP_ABERTURA]).mean(), dias=o.dias.mean(), **ano))
            if v == "stop 8%, EMA 40" and n in ("rompimento", "com keltner"):
                testes.append(dict(teste="T5" if n == "rompimento" else "T6", n=len(o), **sp, cedo=o.R_spy[k5].mean(), recente=o.R_spy[~k5].mean()))
            f = conta(b, todas, todas.r126.to_numpy(), st)
            cs = [conta(b, todas, np.random.default_rng(i).random(len(todas)), st) for i in range(20)]
            fs = np.array([z["final"] for z in cs])
            curvas[n, v] = f["curva"]
            contas.append(dict(entrada=n, saida=v, sorteio_min=fs.min(), sorteio_mediana=np.median(fs), sorteio_max=fs.max(), queda=np.median([z["queda"] for z in cs]), investido=np.mean([z["investido"] for z in cs]), compras=np.mean([z["compras"] for z in cs]),
                               maior_desempenho=f["final"], queda_md=f["queda"]))
    t = pd.DataFrame(testes)
    k = ~t.teste.str.contains("novos")
    t.loc[k, "p_holm"] = av.holm(t.p[k].to_numpy())
    grava(t, "testes")
    grava(pd.DataFrame(lin), "operacoes")
    grava(pd.DataFrame(contas), "contas")
    sp = b.p.spy
    w = (sp.C.to_numpy() + b.spyD - b.spyD[b.bl.ini - 1])[b.bl.ini:] / sp.O.to_numpy()[b.bl.ini]
    print("SPY final", w[-1], "queda", (w / np.maximum.accumulate(w) - 1).min())


if __name__ == "__main__":
    analisar()
