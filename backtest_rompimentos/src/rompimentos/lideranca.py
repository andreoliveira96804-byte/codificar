"""Força relativa em dois níveis: ação contra o ETF do setor e ETF do setor contra o SPY. Plano: ``config/estudo_lideranca.yaml``.

O setor vem do código SIC (*Standard Industrial Classification*) da empresa, traduzido para um ETF. Um arquivo privado e
opcional de listas temáticas tem prioridade sobre o SIC.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import balancos, crescimento, ect, eventos
from . import tendencia as te
from .caminhos import DADOS, RAIZ, RESULTADOS
from .ect_analise import Sorteios

SETORES = DADOS / "brutos" / "setores.parquet"
LISTAS = RAIZ / "relatorio" / "ect" / "listas_tematicas.json"
# faixas de SIC, da mais específica para a mais ampla: vale a primeira que contiver o código
SIC = [(3674, 3674, "SOXX"), (2834, 2836, "XBI"), (8731, 8731, "XBI"), (3841, 3851, "XHE"), (8000, 8099, "XHS"), (6324, 6324, "XHS"), (2911, 2990, "CRAK"), (1381, 1389, "OIH"), (3533, 3533, "OIH"),
       (1311, 1311, "XOP"), (1040, 1044, "GDX"), (1000, 1499, "XME"), (3300, 3399, "XME"), (6020, 6036, "KRE"), (6798, 6798, "XLRE"), (3720, 3729, "ITA"), (3760, 3769, "ITA"), (3812, 3812, "ITA"), (3480, 3489, "ITA"),
       (4512, 4512, "JETS"), (7372, 7372, "IGV"), (7370, 7374, "CLOU"), (3559, 3559, "XLK"), (3570, 3579, "XLK"), (3661, 3679, "XLK"), (3820, 3829, "XLK"), (6000, 6499, "XLF"), (6700, 6799, "XLF"), (6500, 6599, "XLRE"),
       (4900, 4991, "XLU"), (4800, 4899, "XLC"), (4000, 4799, "IYT"), (2000, 2199, "XLP"), (2840, 2844, "XLP"), (2600, 2899, "XLB"), (5800, 5899, "XLY"), (5200, 5999, "XRT"), (1520, 1531, "XLY"), (2300, 2399, "XLY"),
       (2500, 2599, "XLY"), (3000, 3199, "XLY"), (3630, 3652, "XLY"), (3710, 3719, "XLY"), (3750, 3751, "XLY"), (3900, 3999, "XLY"), (7000, 7299, "XLY"), (7800, 7999, "XLY"), (8200, 8299, "XLY"), (2700, 2799, "XLC"),
       (1600, 1799, "XLI"), (2400, 2499, "XLI"), (3200, 3299, "XLI"), (3400, 3799, "XLI"), (5000, 5199, "XLI"), (8700, 8799, "XLI")]


def etf_do_sic(sic: float) -> str:
    return next((e for a, b, e in SIC if a <= sic <= b), "SPY")


def baixar_setores(b: te.Base) -> pd.DataFrame:
    """SIC de cada papel com rompimento em tendência, consultado com o código de negociação que valia no último sinal."""
    import requests
    s = b.sinais(b.romp & b.tend).drop_duplicates("j", keep="last")
    s["tk"], s["dia"] = b.p.tickers[b.p.tk[s.t, s.j]], b.p.datas[s.t]

    def um(x):
        for _ in range(4):
            r = requests.get(f"https://api.massive.com/v3/reference/tickers/{x.tk}", params=dict(date=x.dia), timeout=60)
            if r.status_code in (200, 404):
                return dict(j=x.j, id=b.p.ids[x.j], tk=x.tk, sic=r.json().get("results", {}).get("sic_code") if r.ok else None)
        r.raise_for_status()
    with ThreadPoolExecutor(12) as ex:
        z = pd.DataFrame(ex.map(um, s.itertuples()))
    z["sic"] = pd.to_numeric(z.sic)
    z.to_parquet(SETORES, index=False)
    return z


def precos_etf(datas: np.ndarray, etfs: list[str]) -> pd.DataFrame:
    """Fechamentos ajustados só por desdobramento, como no gráfico."""
    def um(d):
        x = pd.read_parquet(DADOS / "brutos" / "diario" / f"{d}.parquet", columns=["ticker", "fechamento"], filters=[("ticker", "in", etfs)])
        return x.set_index("ticker").fechamento.rename(d)
    with ThreadPoolExecutor(8) as ex:
        c = pd.concat(ex.map(um, datas), axis=1).T.reindex(columns=etfs)
    s = pd.read_parquet(DADOS / "brutos" / "splits_v1.parquet")
    for r in s[s.ticker.isin(etfs)].itertuples():
        c.loc[c.index < str(r.execution_date)[:10], r.ticker] *= r.split_from / r.split_to
    return c


def forca(a: np.ndarray, ref: np.ndarray, n: int = 21, k: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """(acima da EMA, saudável = acima e com a EMA maior do que k pregões antes), só com o que já fechou."""
    r = pd.DataFrame(a / ref)
    m = r.ewm(span=n, adjust=False, ignore_na=True).mean().where(r.notna())
    cima = (r > m).to_numpy()
    return cima, cima & (m > m.shift(k)).to_numpy()


def montar(b: te.Base) -> dict:
    z = pd.read_parquet(SETORES)
    assert (b.p.ids[z.j] == z.id).all()
    z["etf"] = [etf_do_sic(x) for x in z.sic]
    tema = {t: e for e, xs in json.loads(LISTAS.read_text()).items() for t in xs.split(",")} if LISTAS.exists() else {}
    z["etf"] = [tema.get(t, e) for t, e in zip(z.tk, z.etf)]
    etf = np.full(b.p.N, "SPY", dtype=object)
    etf[z.j] = z.etf
    nomes = sorted(set(etf) | {"SPY"})
    c = precos_etf(b.p.datas, nomes)
    ref = c.reindex(columns=etf).to_numpy()
    acima, lider = forca(b.A["C"], ref)
    _, set_lider = forca(c.to_numpy(), c[["SPY"]].to_numpy())
    q = pd.Index(nomes).get_indexer(etf)
    return dict(etf=etf, acima=acima, lider=lider, setor=set_lider[:, q], precos=c, listas=len(tema))


def medidas(curva: np.ndarray, rf: np.ndarray, anos: float) -> dict:
    e = curva / np.r_[1, curva[:-1]] - 1 - rf
    q, g = (curva / np.maximum.accumulate(np.r_[1, curva])[1:] - 1).min(), curva[-1] ** (1 / anos) - 1
    return dict(final=curva[-1], ao_ano=g, queda=q, sharpe=e.mean() / e.std(ddof=1) * 252 ** .5, calmar=g / -q)


def analisar() -> None:
    ect.plano("estudo_lideranca")
    b = te.montar()
    L, D, ini = montar(b), b.p.datas, b.bl.ini
    S = Sorteios(b.bl, 60, 10_000, 42)
    tri = pd.Categorical(pd.PeriodIndex(D, freq="Q").astype(str)).codes.astype(int)
    rf, anos = av.serie_rf(D)[0][ini:], (pd.Timestamp(D[-1]) - pd.Timestamp(D[ini])).days / 365.25
    c = balancos.crescimento(balancos.trimestres(pd.read_parquet(balancos.ARQUIVO)))
    vira = L["lider"] & ~np.vstack([np.zeros((1, b.p.N), bool), L["lider"][:-1]])
    s = b.sinais(b.tend & (b.romp | vira))
    s = crescimento.juntar(s, D, b.p.empresas[b.p.emp[s.t, s.j]], c)
    r = b.A["C"] / L["precos"].reindex(columns=L["etf"]).to_numpy()
    r63 = np.full_like(r, np.nan)
    r63[63:] = r[63:] / r[:-63] - 1
    s["rs63"] = r63[s.t, s.j]
    s = eventos.avaliar(b.m, s, b.bl, te.HS, .001).drop(columns=["e"])
    o = te.operar(b, s)
    t, j = o.t.to_numpy(), o.j.to_numpy()
    o["lider"], o["setor"], o["cresce"] = L["lider"][t, j], L["setor"][t, j], crescimento.filtros(o)["principal"]
    o["dois"] = o.lider & o.setor
    rom, vi, com = b.romp[t, j], vira[t, j], L["etf"][j] != "SPY"
    g, V = o.cresce.to_numpy(), o.vol.to_numpy() >= 2
    cedo = lambda d: D[d.t.to_numpy()] < "2025"
    grava = lambda d, n: (d.to_csv(RESULTADOS / f"lideranca_{n}.csv", index=False), print("\n==", n, "\n", d.round(4).to_string(index=False)))
    testes = []

    def testa(nome, f, d):
        testes.append(dict(teste=nome, n=len(d), **f(d), cedo=f(d[cedo(d)])["valor"], recente=f(d[~cedo(d)])["valor"]))
    dif = lambda y, k: lambda d: S.diferenca(d.t.to_numpy(), d[y].to_numpy(), d[k].to_numpy(), tri[d.t.to_numpy()])
    med = lambda d: S.media(d.t.to_numpy(), d.R_spy.to_numpy())
    gatilho = vi & ~rom & com & g & o.setor.to_numpy()
    testa("T1", dif("exc_20", "lider"), o[rom])
    testa("T2", dif("exc_20", "setor"), o[rom & com])
    testa("T3", dif("R_spy", "dois"), o[rom & com & g])
    testa("T4", med, te.uma_por_vez(o[rom & com & g & o.dois]))
    testa("T5", med, te.uma_por_vez(o[gatilho]))
    z = pd.DataFrame(testes)
    z["p_holm"] = av.holm(z.p.to_numpy())
    grava(z, "testes")
    l, q = o.lider.to_numpy(), o.setor.to_numpy()
    grupos = {"rompimento": rom, "  ação lidera": rom & l, "  ação não lidera": rom & ~l, "  setor lidera": rom & com & q, "  setor não lidera": rom & com & ~q, "  os dois lideram": rom & com & l & q,
              "cresce": rom & g, "cresce, ação lidera": rom & g & l, "cresce, setor lidera": rom & com & g & q, "cresce, setor não lidera": rom & com & g & ~q, "cresce, os dois lideram": rom & com & g & l & q,
              "cresce, volume 2x": rom & g & V, "cresce, volume 2x, setor lidera": rom & com & g & V & q, "cresce, volume 2x, setor não lidera": rom & com & g & V & ~q, "cresce, volume 2x, os dois": rom & com & g & V & l & q,
              "gatilho": gatilho, "gatilho sem exigir setor": vi & ~rom & g, "gatilho sem crescimento": vi & ~rom & com & q}
    lin = []
    for n, k in grupos.items():
        x = o[k]
        u = te.uma_por_vez(x)
        R, sp = np.sort(u.R.to_numpy()), med(u)
        m = pd.DataFrame([medidas(te.conta(b, x, np.random.default_rng(i).random(len(x)))["curva"], rf, anos) for i in range(20)])
        lin.append(dict(grupo=n, n=len(u), exc_20=x.exc_20.mean(), exc_60=x.exc_60.mean(), R=R.mean(), R_spy=sp["valor"], inf=sp["ic_inf"], sup=sp["ic_sup"], ganhou=(R > 0).mean(), pf=R[R > 0].sum() / -R[R <= 0].sum(), pf_sem10=R[:-10][R[:-10] > 0].sum() / -R[R <= 0].sum(),
                        **{f"pf_{a}": v[v > 0].sum() / -v[v <= 0].sum() for a, v in u.R.groupby(pd.Series(D[u.t]).str[:4].to_numpy())}, **m.median().to_dict(), final_min=m.final.min(), final_max=m.final.max()))
    grava(pd.DataFrame(lin), "grupos")
    for n, k in (("todos", rom), ("cresce", rom & g)):
        x = o[k].dropna(subset=["rs63"])
        grava(x.assign(q=pd.qcut(x.rs63, 5, labels=False)).groupby("q").agg(de=("rs63", "min"), ate=("rs63", "max"), n=("R", "size"), exc_20=("exc_20", "mean"), exc_60=("exc_60", "mean"), R=("R", "mean"), R_spy=("R_spy", "mean")).reset_index(), f"rs63_{n}")
    o.assign(etf=L["etf"][j], tk=b.p.tickers[b.p.tk[t, j]], rom=rom, vira=vi).to_parquet(DADOS / "ect" / "lideranca_sinais.parquet")


def main() -> None:
    if sys.argv[1:] == ["setores"]:
        z = baixar_setores(te.montar())
        print("papéis", len(z), "sem SIC", int(z.sic.isna().sum()))
    else:
        analisar()


if __name__ == "__main__":
    main()
