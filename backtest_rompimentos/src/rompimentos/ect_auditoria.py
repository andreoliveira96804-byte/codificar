"""Conferências do estudo das notas ECT.

* ``planilha``: confere a planilha contra os preços (gap informado × gap na abertura, repetições);
* ``refazer``: recalcula os retornos direto dos arquivos brutos, com outro código, e refaz os testes por regressão;
* ``embaralhar``: sorteia as notas dentro do trimestre para ver se o teste acusa efeito onde não existe;
* ``horario``: a diferença entre notas para quem compra mais tarde no mesmo dia;
* ``periodos``: a diferença entre notas por parte do dia e por ano (acrescentada depois da primeira rodada).
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import statsmodels.formula.api as smf

from . import ect
from .baixar import _gravar
from .calendario import tabela
from .caminhos import BRUTOS
from .ect_analise import EVENTOS, Sorteios, csv
from .massive import obter
from .protocolo import Bloco

BARRAS = ect.PASTA / "barras_5min.parquet"
MOMENTOS = {"9:30": 0, "10:00": 6, "10:30": 12, "11:00": 18, "12:00": 30, "14:00": 54}      # posição da barra de 5 minutos


def _ler() -> tuple[pd.DataFrame, np.ndarray, Sorteios, dict]:
    x, pl = pd.read_parquet(EVENTOS), ect.plano()
    datas = np.array(sorted(p.stem for p in (BRUTOS / "diario").glob("*.parquet")))
    i = pl["inferencia"]
    return x, datas, Sorteios(Bloco("ect", int(x.g.min()), len(datas) - 1), i["bloco"], i["reamostragens"], i["semente"], i["ic"]), pl


def planilha() -> None:
    """O gap informado deve parecer com o da abertura, e cada linha deve ser um evento só."""
    es = ect.montar()
    x, Oa, Ca = es.ev, es.p.O * es.p.M, es.p.C * es.p.M
    a = Oa[x.g, x.j] / Ca[x.g - 1, x.j] - 1
    longe = np.abs(a - x.gap) > .10
    csv(x.assign(gap_abertura=a)[longe][["tk", "gap_d", "gap", "gap_abertura"]], "auditoria_gaps_distantes")
    print(csv(pd.DataFrame([dict(eventos=len(x), com_gap_na_abertura=int(np.isfinite(a).sum()), correlacao=pd.Series(a).corr(x.gap), diferenca_absoluta_mediana=np.nanmedian(np.abs(a - x.gap)), distantes_mais_de_10pp=int(longe.sum()),
                                 linhas_repetidas=int(x.duplicated(["tk", "gap_d"]).sum()), eventos_da_mesma_call=int(x.duplicated(["tk", "call_d"]).sum()), sem_preco_na_hora=int(x.p0.isna().sum()))]), "auditoria_planilha").T.to_string())


def refazer() -> None:
    """Outro caminho: ticker e preço do arquivo diário bruto, desdobramentos do cadastro, sem usar o painel nem o motor de eventos."""
    x, datas, _, _ = _ler()
    quer = {}
    for r in x.itertuples():
        for k in (r.e1, r.e1 + 10, r.e0 + 10):
            if k < len(datas):
                quer.setdefault(k, set()).add(r.tk)
    ab = {}
    for k, ts in quer.items():
        t = pq.read_table(BRUTOS / "diario" / f"{datas[k]}.parquet", columns=["ticker", "abertura"]).to_pandas().set_index("ticker").abertura
        ab.update({(tk, k): t.get(tk, np.nan) for tk in ts | {"SPY"}})
    sp = pd.concat([pd.read_parquet(BRUTOS / f"{n}.parquet")[["ticker", "execution_date", "split_from", "split_to"]] for n in ("splits", "splits_v1")]).drop_duplicates(["ticker", "execution_date"])
    dv = pd.read_parquet(BRUTOS / "dividendos.parquet")[["ticker", "ex_dividend_date", "cash_amount"]].drop_duplicates()
    sp, dv = ({t: g for t, g in d.groupby("ticker")} for d in (sp, dv))
    c, out = .001, []

    def ret(tk: str, a: int, b: int, p0: float, spy0: float) -> tuple[float, float]:
        if b >= len(datas):
            return np.nan, np.nan
        fator = div = 0.0
        fator = 1.0
        for r in sp.get(tk, pd.DataFrame()).itertuples():
            if datas[a] < r.execution_date <= datas[b]:
                fator *= r.split_to / r.split_from
        for r in dv.get(tk, pd.DataFrame()).itertuples():
            if datas[a] < r.ex_dividend_date <= datas[b]:
                div += r.cash_amount
        dspy = sum(r.cash_amount for r in dv["SPY"].itertuples() if datas[a] < r.ex_dividend_date <= datas[b])
        y = ((1 - c) * ab[(tk, b)] * fator + div) / ((1 + c) * p0) - 1
        return y, y - ((ab[("SPY", b)] + dspy) / spy0 - 1)

    for r in x.itertuples():
        f = ret(r.tk, r.e1, r.e1 + 10, ab.get((r.tk, r.e1), np.nan), ab.get(("SPY", r.e1), np.nan))
        h = ret(r.tk, r.e0, r.e0 + 10, r.p0, r.spy0)
        out.append((*f, *h))
    y = pd.DataFrame(out, columns=["f_ret", "f_exc", "h_ret", "h_exc"], index=x.index)
    lin = []
    for m in ("f", "h"):
        d = (y[f"{m}_exc"] - x[f"{m}_exc_10"]).abs()
        so = x[f"{m}_exc_10"].notna() & y[f"{m}_exc"].isna()
        lin.append(dict(momento=m, eventos=int(x[f"{m}_exc_10"].notna().sum()), refeitos=int(d.notna().sum()), iguais_ate_0_01pp=int((d < 1e-4).sum()), diferentes=int((d >= 1e-4).sum()), maior_diferenca=float(d.max()), sem_preco_no_ticker_original=int(so.sum())))
        q = x.assign(d=d, novo=y[f"{m}_exc"])[(d >= 1e-4) | so]
        print(m, "diferenças:", q[["tk", "gap_d", f"{m}_exc_10", "novo"]].round(4).to_string() if len(q) < 60 else len(q))
    csv(pd.DataFrame(lin), "auditoria_retornos_refeitos")
    # mesmos testes por regressão com efeito de trimestre e erros agrupados por mês
    z, lin = pd.concat([x[["g", "faixa", "A", "trimestre", "gap_d"]], y], axis=1), []
    z["mes"] = pd.Categorical(z.gap_d.str[:7]).codes
    z["alta"], z["rompeu"] = (z.faixa == "alta").astype(float), z.A
    for t, d, v, m in (("P1", z[z.faixa != "média"], "alta", "h_exc"), ("P2", z[z.A.notna()], "rompeu", "f_exc"), ("P3", z[(z.faixa != "média") & (z.A == 1)], "alta", "f_exc")):
        d = d.dropna(subset=[m])
        r = smf.ols(f"{m} ~ {v} + C(trimestre)", d).fit(cov_type="cluster", cov_kwds={"groups": d.mes})
        lin.append(dict(teste=t, eventos=len(d), diferenca=r.params[v], erro_padrao_por_mes=r.bse[v], t=r.tvalues[v], p=r.pvalues[v]))
    print(csv(pd.DataFrame(lin), "auditoria_testes_por_regressao").to_string())


def embaralhar(n: int = 2000) -> None:
    """Troca as faixas de lugar dentro do trimestre. Mede a taxa de alarme falso e onde a diferença real cai nessa distribuição."""
    x, _, s, pl = _ler()
    rng, lin = np.random.default_rng(pl["inferencia"]["semente"]), []
    curto = Sorteios(Bloco("ect", s.ini, s.ini + s.n - 1), pl["inferencia"]["bloco"], 1000, 1)
    ab = x[x.faixa != "média"]
    for t, d, m in (("P1", ab, "h_exc_10"), ("P3", ab[ab.A == 1], "f_exc_10")):
        d = d.dropna(subset=[m])
        y, g, q, tt = d[m].to_numpy(), (d.faixa == "alta").to_numpy(), d.q.to_numpy(), d.g.to_numpy()
        ordem = np.argsort(q, kind="stable")
        y, g, q, tt = y[ordem], g[ordem], q[ordem], tt[ordem]
        real, falsos, ps = s.ponto(y, g, q), np.empty(n), []
        for i in range(n):
            gg = g[np.lexsort((rng.random(len(g)), q))]
            falsos[i] = s.ponto(y, gg, q)
            if i < 400:
                ps.append(curto.diferenca(tt, y, gg, q)["p"])
        lin.append(dict(teste=t, diferenca_real=real, desvio_embaralhado=falsos.std(ddof=1), maior_embaralhada=np.abs(falsos).max(), embaralhamentos=n, p_embaralhamento=(1 + (np.abs(falsos) >= abs(real)).sum()) / (n + 1),
                        alarme_falso_a_5pct=float(np.mean(np.array(ps) < .05)), testes_de_alarme=len(ps)))
    print(csv(pd.DataFrame(lin), "auditoria_embaralhamento").to_string())


# ------------------------------------------------------------------ comprar mais tarde no mesmo dia
def _dia(tk: str, data: str, abre: int) -> pd.DataFrame:
    r = obter(f"/v2/aggs/ticker/{tk}/range/5/minute/{abre}/{abre + 390 * 60_000 - 1}", dict(adjusted="false", sort="asc", limit=5000)).get("results") or []
    return pd.DataFrame([dict(tk=tk, data=data, k=(b["t"] - abre) // 300_000, o=b["o"], c=b["c"], v=b["v"], vw=b.get("vw", b["c"])) for b in r if b["t"] >= abre])


def baixar() -> None:
    x = pd.read_parquet(EVENTOS)
    q = pd.concat([x[["tk", "uso_d"]], x[["uso_d"]].assign(tk="SPY")]).drop_duplicates()
    d = pd.read_parquet(BARRAS) if BARRAS.exists() else pd.DataFrame(columns=["tk", "data"])
    falta = q[~pd.MultiIndex.from_frame(q).isin(pd.MultiIndex.from_frame(d[["tk", "data"]].drop_duplicates()))]
    if len(falta):
        abre = tabela().set_index("data").abre_ms
        with ThreadPoolExecutor(32) as ex:
            d = pd.concat([*([d] if len(d) else []), *ex.map(lambda z: _dia(z[0], z[1], int(abre[z[1]])), falta[["tk", "uso_d"]].itertuples(index=False, name=None))], ignore_index=True)
        _gravar(d, BARRAS)
    print("barras de 5 minutos:", len(d), "| pares:", d.groupby(["tk", "data"]).ngroups, "de", len(q), "| pedidos agora:", len(falta))


def horario() -> None:
    """Diferença alta − baixa do preço de cada horário até o fechamento do dia e até a abertura 10 pregões depois."""
    x, _, s, _ = _ler()
    b = pd.read_parquet(BARRAS)
    P = b.pivot_table(index=["tk", "data"], columns="k", values="vw").reindex(columns=range(78))
    P = P.ffill(axis=1)                                             # sem negócio na barra: último preço conhecido
    lin, rec = [], x.gap_d >= "2025"
    for periodo, grupo, d in ((p, h, x[k & (x.horario == h)]) for p, k in (("2023 a 2026", rec | True), ("2025–2026", rec)) for h in ("véspera", "manhã")):
        acao, spy = P.reindex(pd.MultiIndex.from_arrays([d.tk, d.uso_d])).to_numpy(), P.reindex(pd.MultiIndex.from_arrays([["SPY"] * len(d), d.uso_d])).to_numpy()
        for nome, k in MOMENTOS.items():
            if grupo == "manhã" and k < 6:
                continue
            a, m = d.p0.to_numpy() / acao[:, k], d.spy0.to_numpy() / spy[:, k]          # troca o preço de entrada
            for alvo in ("0", "10"):
                r, e = d[f"h_ret_{alvo}"].to_numpy(), d[f"h_exc_{alvo}"].to_numpy()
                y = (1 + r) * a - (1 + r - e) * m
                ab = (d.faixa != "média").to_numpy() & ~np.isnan(y)
                i = s.diferenca(d.g.to_numpy()[ab], y[ab], (d.faixa == "alta").to_numpy()[ab], d.q.to_numpy()[ab])
                lin.append(dict(periodo=periodo, call=grupo, compra=nome, ate="fechamento do dia" if alvo == "0" else "abertura 10 pregões depois", eventos=int(ab.sum()), media_alta=np.nanmean(y[(d.faixa == "alta").to_numpy()]),
                                media_baixa=np.nanmean(y[(d.faixa == "baixa").to_numpy()]), diferenca=i["valor"], ic_inf=i["ic_inf"], ic_sup=i["ic_sup"], p=i["p"]))
    print(csv(pd.DataFrame(lin), "horario_de_compra").round(4).to_string())


def periodos() -> None:
    """Parte do dia do gap × depois do fechamento, por período. Os prazos de 40 e 60 pregões usam blocos longos."""
    x, _, s, pl = _ler()
    i = pl["inferencia"]
    longo = Sorteios(Bloco("ect", s.ini, s.ini + s.n - 1), i["bloco_horizontes_longos"], i["reamostragens"], i["semente"], i["ic"])
    ano = x.gap_d.str[:4]
    rec = {"2023 a 2026": ano > "0", "2023–2024": ano < "2025", "2025–2026": ano >= "2025", **{a: ano == a for a in ("2023", "2024", "2025", "2026")}}
    med = {"dia do gap": ("h_exc_0", s), **{f"após o fechamento, {h} pregões": (f"f_exc_{h}", s if h <= 20 else longo) for h in (5, 10, 20, 40, 60)}, "na hora, 10 pregões": ("h_exc_10", s), "na hora, 20 pregões": ("h_exc_20", s)}
    dif, grp = [], []
    for nome, k in rec.items():
        for rot, (col, so) in med.items():
            z = x[k & x[col].notna()]
            ab = z[z.faixa != "média"]
            for col_r, so_r in ((col, so),) if col in ("f_exc_10", "f_exc_20") else ():      # P3 em cada período
                w = ab[ab.A == 1]
                r = so_r.diferenca(w.g.to_numpy(), w[col_r].to_numpy(), (w.faixa == "alta").to_numpy(), w.q.to_numpy())
                dif.append(dict(periodo=nome, medida=f"só quem rompeu, {rot}", altas=int((w.faixa == "alta").sum()), baixas=int((w.faixa == "baixa").sum()), diferenca=r["valor"], ic_inf=r["ic_inf"], ic_sup=r["ic_sup"], erro_padrao=r["erro_padrao"], p=r["p"]))
                for f in ect.FAIXAS:
                    y = z[(z.faixa == f) & (z.A == 1)]
                    m = so_r.media(y.g.to_numpy(), y[col].to_numpy())
                    grp.append(dict(periodo=nome, medida=f"só quem rompeu, {rot}", faixa=f, eventos=len(y), acima_spy=m["valor"], ic_inf=m["ic_inf"], ic_sup=m["ic_sup"], p=m["p"], bateu_spy=(y[col] > 0).mean()))
            r = so.diferenca(ab.g.to_numpy(), ab[col].to_numpy(), (ab.faixa == "alta").to_numpy(), ab.q.to_numpy())
            dif.append(dict(periodo=nome, medida=rot, altas=int((ab.faixa == "alta").sum()), baixas=int((ab.faixa == "baixa").sum()), diferenca=r["valor"], ic_inf=r["ic_inf"], ic_sup=r["ic_sup"], erro_padrao=r["erro_padrao"], p=r["p"]))
            for f in ect.FAIXAS:
                y = z[z.faixa == f]
                m = so.media(y.g.to_numpy(), y[col].to_numpy())
                grp.append(dict(periodo=nome, medida=rot, faixa=f, eventos=len(y), acima_spy=m["valor"], ic_inf=m["ic_inf"], ic_sup=m["ic_sup"], p=m["p"], bateu_spy=(y[col] > 0).mean()))
    d = csv(pd.DataFrame(dif), "periodos_diferenca")
    csv(pd.DataFrame(grp), "periodos_por_faixa")
    a, b = (d[d.periodo == p].set_index("medida") for p in ("2023–2024", "2025–2026"))
    q = pd.DataFrame(dict(diferenca_entre_periodos=a.diferenca - b.diferenca, erro_padrao=np.hypot(a.erro_padrao, b.erro_padrao)))
    q["z"] = q.diferenca_entre_periodos / q.erro_padrao
    print(csv(q.reset_index(), "periodos_comparacao").round(4).to_string())
    # trajetória média desde a liberação da nota, só com eventos que têm os 60 pregões
    c, lin = x[x.h_exc_60.notna()], []
    for nome in ("2023–2024", "2025–2026"):
        for f in ect.FAIXAS:
            z = c[rec[nome].reindex(c.index) & (c.faixa == f)]
            lin += [dict(periodo=nome, faixa=f, h=h, eventos=len(z), acima_spy=z[f"h_exc_{h}"].mean()) for h in range(61)]
    csv(pd.DataFrame(lin), "periodos_trajetoria")
    # correlação de postos entre nota e resultado, dentro de cada trimestre
    lin = []
    for nome in ("2023 a 2026", "2023–2024", "2025–2026"):
        for c in ("h_exc_10", "f_exc_10"):
            z = x[rec[nome] & x[c].notna()]
            ic = np.array([g.nota.corr(g[c], method="spearman") for _, g in z.groupby("trimestre")])
            lin.append(dict(periodo=nome, medida=c, eventos=len(z), trimestres=len(ic), correlacao_media=ic.mean(), t=ic.mean() / (ic.std(ddof=1) / np.sqrt(len(ic))), trimestres_positivos=int((ic > 0).sum())))
    print(csv(pd.DataFrame(lin), "periodos_correlacao").round(3).to_string())
    # memória de nomes: a parte da nota que some ao esconder o nome da empresa prevê retorno?
    k = x[x.nota_cega.notna()]
    lin = [dict(medida=c, eventos=int(k[c].notna().sum()), nota=k.nota.corr(k[c], method="spearman"), nota_escondida=k.nota_cega.corr(k[c], method="spearman"),
                diferenca_das_notas=(k.nota - k.nota_cega).corr(k[c], method="spearman")) for c in ("h_exc_0", "h_exc_10", "f_exc_10", "f_exc_20", "f_exc_60")]
    print(csv(pd.DataFrame(lin), "periodos_nota_escondida").round(3).to_string())


if __name__ == "__main__":
    for etapa in sys.argv[1:]:
        globals()[etapa]()
