"""Compra no rompimento da faixa de abertura (primeiros 15 ou 30 minutos) do pregão seguinte ao sinal, com stop curto.

Checagem posterior ao plano ``config/estudo_ect_operar.yaml``. Regras fixadas antes de calcular os retornos:
- a faixa vai da abertura até o minuto 15 ou 30; compra quando o preço passa da máxima dela, no mesmo pregão, pagando o maior
  valor entre a máxima e a abertura daquela barra de 5 minutos; se não passar, não há operação;
- stop na mínima da faixa, na mínima do dia do sinal, na mínima da faixa só no dia da compra, ou nenhum;
- sem stop tocado, vende na abertura, 20 pregões depois do pregão da compra;
- se a própria barra da compra também toca o stop, conta como stop. Abertura abaixo do stop vende na abertura.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import ect_barras, ect_operar
from .ect_analise import csv
from .ect_entradas import NB
from .ect_operar import LOGO, PEDIDA, STOP, STOP_ABERTURA, STOP_HORA, Mesa

VENDA, CEDO, ABERTURA = "20 pregões", "até 20 pregões", "abertura"
FAIXAS = {"faixa de 15 min": 3, "faixa de 30 min": 6}
SEM, FAIXA, SINAL, UM_DIA = "sem stop", "mínima da faixa", "mínima do dia do sinal", "mínima da faixa, só no 1º dia"


def comprar(s: pd.DataFrame, tk: np.ndarray, n: int) -> pd.DataFrame:
    """Uma linha por sinal com barras no pregão seguinte. pe vazio: a máxima da faixa não foi rompida."""
    lin = []
    for papel, z in s.assign(tk=tk).groupby("tk"):
        arq = ect_barras.PASTA / f"{papel}.parquet"
        if not arq.exists():
            continue
        b = pd.read_parquet(arq)
        dia = {d: x for d, x in b[b.d.isin(z.e)].groupby("d")}
        for r in z.itertuples():
            x = dia.get(r.e)
            if x is None or not (x.k < n).any():
                continue
            k, o, h, l = (x[c].to_numpy() for c in ("k", "o", "h", "l"))
            topo, piso = h[k < n].max(), l[k < n].min()
            q = np.flatnonzero((k >= n) & (h > topo))
            a = q[0] if len(q) else None
            lin.append(dict(i=r.i, j=r.j, t=r.t, k=NB, e=r.e, topo=topo, piso=piso, ke=0 if a is None else k[a], pe=np.nan if a is None else max(topo, o[a]), minima_e=np.nan if a is None else l[a:].min()))
    return pd.DataFrame(lin)


def com_stop(mesa: Mesa, o: pd.DataFrame, nivel: np.ndarray, so_no_dia: bool = False) -> pd.DataFrame:
    """Troca a venda por prazo pela do stop, quando ele vem antes. nivel: preço na escala do pregão da compra."""
    p, o = mesa.es.p, o.copy()
    x, kx, px, mot = (o[c].to_numpy().copy() for c in ("x", "kx", "px", "motivo"))
    for q, (e, j, m) in enumerate(zip(o.e, o.j, o.minima_e)):
        s = nivel[q]
        if m <= s:                                                  # comprou já abaixo do stop: vende no próprio preço da compra
            x[q], kx[q], px[q], mot[q] = e, STOP_HORA, min(s, o.pe.iat[q]), STOP
            continue
        for z in () if so_no_dia else range(e + 1, x[q]):
            v = s * p.M[e, j] / p.M[z, j]
            if p.O[z, j] <= v:
                x[q], kx[q], px[q], mot[q] = z, 0, p.O[z, j], STOP_ABERTURA
                break
            if p.L[z, j] <= v:
                x[q], kx[q], px[q], mot[q] = z, STOP_HORA, v, STOP
                break
    return mesa.medir(o.assign(x=x, kx=kx, px=px, motivo=mot))


def combinacoes(mesa: Mesa, s: pd.DataFrame) -> pd.DataFrame:
    """Todas as compras e stops para um conjunto de sinais, só nos que já completaram o prazo de venda."""
    p, tk = mesa.es.p, mesa.es.ev.tk.to_numpy()
    s = s.drop_duplicates("i")
    minima_sinal = lambda o: p.L[o.t, o.j] * p.M[o.t, o.j] / p.M[o.e, o.j]
    base = mesa.operar(s, VENDA)
    partes = [base.assign(compra=ABERTURA, stop=SEM, nivel=np.nan), com_stop(mesa, base, minima_sinal(base)).assign(compra=ABERTURA, stop=SINAL, nivel=minima_sinal(base)),
              mesa.operar(s, "stop de 2 ATR").assign(compra=ABERTURA, stop="2 ATR", nivel=lambda o: o.pe - 2 * mesa.kd["atr"][o.e - 1, o.j] / p.M[o.e, o.j])]
    for nome, n in FAIXAS.items():
        c = comprar(s[s.i.isin(base.i)], tk[s[s.i.isin(base.i)].i], n)
        o = mesa.operar(c, VENDA)
        partes.append(o.assign(compra=nome, stop=SEM, nivel=np.nan))
        for st, v in ((FAIXA, o.piso.to_numpy()), (SINAL, minima_sinal(o)), (UM_DIA, o.piso.to_numpy())):
            partes.append(com_stop(mesa, o, v, st == UM_DIA).assign(compra=nome, stop=st, nivel=v))
        partes.append(c[c.pe.isna()].assign(compra=nome, stop="não comprou"))
    return pd.concat(partes, ignore_index=True)


def analisar() -> None:
    from .ect_operar_analise import IC, Resultados
    mesa, d, ent, _ = ect_operar.preparar()
    nota, datas = mesa.es.ev.nota.to_numpy(), mesa.es.p.datas
    r, tudo, lin = Resultados(mesa, d, ent, pd.read_parquet(ect_operar.OPERACOES)), [], []
    for nome, s in ((CEDO, ent[CEDO]), (PEDIDA, ent[PEDIDA]), (LOGO, ect_operar.logo(mesa.es))):
        o = combinacoes(mesa, s[nota[s.i] >= r.nota]).assign(sinal=nome)
        o["nota"], o["data"] = nota[o.i], datas[o.t]
        tudo.append(o)
        base = o[(o.compra == ABERTURA) & (o.stop == SEM)].set_index("i")
        for (c, st), z in o[o.pe.notna()].groupby(["compra", "stop"], sort=False):
            com_barras = base if c == ABERTURA else base[base.index.isin(o[o.compra == c].i)]
            y = z.set_index("i").exc.reindex(com_barras.index).fillna(0) - com_barras.exc    # por sinal: quem não comprou fica com zero
            dif = r.s.media(com_barras.t.to_numpy().astype(int), y.to_numpy()) if st != SEM or c != ABERTURA else {}
            risco = (1 - z.nivel / z.pe).where(lambda v: v > 0)
            m = r.resumo(z, VENDA, sinal=nome, compra=c, stop=st)
            lin.append({**m, "sinais": len(com_barras), "cedo": z.exc[z.data < "2025"].mean(), "recente": z.exc[z.data >= "2025"].mean(), "distancia_do_stop": risco.median(), "stopadas": z.motivo.isin([STOP, STOP_ABERTURA]).mean(),
                        "stop_no_1o_dia": (z.motivo.eq(STOP) & (z.x == z.e)).mean(), "em_riscos": (z.ret / risco).mean(), "pior": z.ret.min(), "dif_por_sinal": y.mean(), **{f"dif_{k}": dif.get(k, np.nan) for k in IC}})
    pd.concat(tudo, ignore_index=True).to_parquet(ect_operar.OPERACOES.with_name("faixa_operacoes.parquet"))
    t = csv(pd.DataFrame(lin), "operar_posterior_faixa")
    print(t[["sinal", "compra", "stop", "sinais", "operacoes", "retorno", "acima_spy", "ic_inf", "ic_sup", "p", "cedo", "recente", "com_25pb"]].round(4).to_string())
    print(t[["sinal", "compra", "stop", "ganhou", "ganho_medio", "perda_media", "distancia_do_stop", "stopadas", "stop_no_1o_dia", "em_riscos", "pior", "pregoes", "dif_por_sinal", "dif_ic_inf", "dif_ic_sup", "dif_p"]].round(4).to_string())


if __name__ == "__main__":
    sys.exit(analisar())
