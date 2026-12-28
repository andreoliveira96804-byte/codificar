"""O crescimento de receita e lucro separa os rompimentos que andam? Plano: ``config/estudo_crescimento.yaml``."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import balancos, ect, eventos
from . import tendencia as te
from .caminhos import RESULTADOS
from .ect_analise import Sorteios


def juntar(s: pd.DataFrame, datas: np.ndarray, cik: np.ndarray, c: pd.DataFrame, validade: int = 200) -> pd.DataFrame:
    """Acrescenta a cada sinal o crescimento conhecido no fechamento do dia. Balanço velho demais fica vazio."""
    out = s.copy()
    dia = pd.to_datetime(datas[s.t.to_numpy()]).to_numpy("datetime64[ns]")
    esq = pd.DataFrame(dict(cik=pd.array(np.asarray(cik, str), dtype="string"), dia=dia, n=np.arange(len(s)))).sort_values("dia")
    for campo in ("receita", "lucro"):
        d = c[c.campo == campo].copy()
        d["cik"], d["dia"] = d.cik.astype("string"), pd.to_datetime(d.publicado).to_numpy("datetime64[ns]")
        z = pd.merge_asof(esq, d.sort_values("dia"), on="dia", by="cik").sort_values("n")
        velho = ~((z.dia - pd.to_datetime(z.fim)).dt.days <= validade).to_numpy()
        for k, a, b in (("", "atual", "ano_antes"), ("_antes", "anterior", "anterior_ano_antes")):
            g = balancos.taxa(z[a].to_numpy(), z[b].to_numpy())
            out[campo + k] = np.where(velho, np.nan, g)
    return out


def filtros(s: pd.DataFrame) -> dict[str, np.ndarray]:
    r, l = s.receita, s.lucro
    f = {"principal": (r >= .25) & (l >= .25), "receita": r >= .25, "lucro": l >= .25, "forte": (r >= .4) & (l >= .4), "perfil micron": (r >= .35) & (l >= 1)}
    f["acelerando"] = f["principal"] & (r > s.receita_antes)
    return {k: v.to_numpy() for k, v in f.items()}


def analisar() -> None:
    ect.plano("estudo_crescimento")
    b = te.montar()
    S, D = Sorteios(b.bl, 60, 10_000, 42), b.p.datas
    tri = pd.Categorical(pd.PeriodIndex(D, freq="Q").astype(str)).codes.astype(int)
    c = balancos.crescimento(balancos.trimestres(pd.read_parquet(balancos.ARQUIVO)))
    s = b.sinais(b.romp & b.tend)
    s = juntar(s, D, b.p.empresas[b.p.emp[s.t, s.j]], c)
    s["forca"], s["tem"] = b.forte[s.t, s.j], s.receita.notna() & s.lucro.notna()
    s = eventos.avaliar(b.m, s, b.bl, te.HS, .001).drop(columns=["e"])
    todas = te.operar(b, s)
    todas["passa"] = filtros(todas)["principal"]
    F, V = filtros(todas), todas.vol.to_numpy() >= 2
    fo, tem = todas.forca.to_numpy(), todas.tem.to_numpy()
    cedo = lambda t: D[t] < "2025"
    grava = lambda d, n: (d.to_csv(RESULTADOS / f"crescimento_{n}.csv", index=False), print("\n==", n, "\n", d.round(4).to_string(index=False)))
    print("rompimentos fortes", fo.sum(), "com balanço", (fo & tem).sum(), "só tendência", len(s), "com balanço", tem.sum())

    testes = []

    def testa(nome, f, d):
        k = cedo(d.t.to_numpy())
        testes.append(dict(teste=nome, n=len(d), **f(d), cedo=f(d[k])["valor"], recente=f(d[~k])["valor"]))
    dif = lambda col: lambda d: S.diferenca(d.t.to_numpy(), d[col].to_numpy(), d.passa.to_numpy(), tri[d.t.to_numpy()])
    med = lambda d: S.media(d.t.to_numpy(), d.R_spy.to_numpy())
    base = todas[fo & tem]
    testa("T1", dif("exc_20"), base)
    testa("T2", dif("R_spy"), base)
    testa("T3", med, te.uma_por_vez(todas[fo & F["principal"]]))
    testa("T4", med, te.uma_por_vez(todas[fo & F["principal"] & V]))
    t = pd.DataFrame(testes)
    t["p_holm"] = av.holm(t.p.to_numpy())
    grava(t, "testes")

    mu = todas.j.to_numpy() == np.flatnonzero([(b.p.empresas[b.p.emp[-1, j]] == "0000723125") for j in range(b.p.N)])[0]
    grupos = {"sem filtro": fo, "com balanço": fo & tem, "não passa": fo & tem & ~F["principal"], "sem balanço": fo & ~tem} | {k: fo & v for k, v in F.items()} | {
        "principal + volume 2x": fo & F["principal"] & V, "perfil micron + volume 2x": fo & F["perfil micron"] & V, "principal + keltner": fo & F["principal"] & todas.kelt.to_numpy(),
        "principal sem a Micron": fo & F["principal"] & ~mu, "só tendência, sem filtro": np.ones(len(s), bool), "só tendência + principal": F["principal"], "só tendência + principal + volume 2x": F["principal"] & V,
        "só tendência + perfil micron": F["perfil micron"], "tendência sem os 50% + principal": F["principal"] & ~fo}
    lin = []
    for n, k in grupos.items():
        x = todas[k]
        o = te.uma_por_vez(x)
        R, sp = np.sort(o.R.to_numpy()), med(o)
        f = [te.conta(b, x, np.random.default_rng(i).random(len(x))) for i in range(20)]
        g = te.conta(b, x, x.receita.fillna(-9).to_numpy())
        lin.append(dict(grupo=n, n=len(o), acoes=o.j.nunique(), exc_20=x.exc_20.mean(), exc_60=x.exc_60.mean(), R=o.R.mean(), R_spy=sp["valor"], inf=sp["ic_inf"], sup=sp["ic_sup"], mediana=np.median(R), sem_1pct=R[: int(len(R) * .99)].mean(), ganhou=(R > 0).mean(), dias=o.dias.mean(),
                        **o.R_spy.groupby(pd.Series(D[o.t]).str[:4].to_numpy()).mean().to_dict(), conta=np.median([z["final"] for z in f]), conta_min=min(z["final"] for z in f), conta_max=max(z["final"] for z in f), queda=np.median([z["queda"] for z in f]), investido=np.mean([z["investido"] for z in f]), compras=np.mean([z["compras"] for z in f]), conta_receita=g["final"], queda_receita=g["queda"]))
    grava(pd.DataFrame(lin), "grupos")
    x = base.assign(faixa=pd.cut(base.receita, [-np.inf, 0, .1, .25, .5, 1, np.inf], right=False).astype(str), lucro_f=np.select([base.lucro == np.inf, base.lucro >= 1, base.lucro >= .25, base.lucro >= 0], ["virou lucro", "+100%", "+25 a 100%", "0 a 25%"], "caiu/prejuízo"))
    for q in ("faixa", "lucro_f"):
        grava(x.groupby(q).agg(n=("R", "size"), exc_20=("exc_20", "mean"), exc_60=("exc_60", "mean"), R=("R", "mean"), R_spy=("R_spy", "mean")).reset_index(), q)
    o = te.uma_por_vez(todas[fo & mu])
    print(o.assign(de=D[o.e], ate=D[o.x])[["de", "ate", "receita", "lucro", "passa", "R"]].round(2).to_string())


if __name__ == "__main__":
    analisar()
