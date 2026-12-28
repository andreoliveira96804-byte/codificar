"""Estudo das notas ECT (earnings call transcript): eventos, preços e classificação dos rompimentos.

A planilha do usuário traz uma linha por gap de alta depois da divulgação de resultados, com a nota da
teleconferência e a hora a partir da qual ela podia ser usada. Aqui nada olha resultado: só monta a base.
Plano de análise congelado em ``config/estudo_ect.yaml``.
"""
from __future__ import annotations

import dataclasses
import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from . import ajustes, avaliacao, intradiario, painel, protocolo, sinais, terminais, universo
from .abertura import _um
from .baixar import _gravar
from .calendario import tabela
from .caminhos import BRUTOS, DADOS, RAIZ
from .carteira import Mercado
from .painel import Painel
from .protocolo import Bloco

PASTA = DADOS / "ect"
PLANILHA = PASTA / "notas_ect.xlsx"
PRECOS = PASTA / "preco_na_hora.parquet"
COLUNAS = {"Ticker": "tk", "Data do gap": "gap_d", "Nota ECT": "nota", "Faixa da nota": "faixa", "Gap no pré-mercado": "gap", "Data da call": "call_d",
           "Hora da call (Nova York)": "call_h", "Horário da call": "horario", "Usar a nota a partir de": "uso_d", "Hora de uso (Nova York)": "uso_h",
           "Nota com nomes escondidos": "nota_cega"}
FAIXAS = ("baixa", "média", "alta")


def plano(nome: str = "estudo_ect") -> dict:
    """Lê o plano congelado e recusa arquivo diferente do registrado."""
    b = (RAIZ / "config" / f"{nome}.yaml").read_bytes()
    if hashlib.sha256(b).hexdigest() != (RAIZ / "config" / f"{nome}.sha256").read_text().split()[0]:
        raise RuntimeError(f"{nome}.yaml difere do registrado")
    return yaml.safe_load(b)


def planilha() -> pd.DataFrame:
    x = pd.read_excel(PLANILHA).rename(columns=COLUNAS)[list(COLUNAS.values())]
    for c in ("gap_d", "uso_d", "call_d"):
        x[c] = x[c].dt.strftime("%Y-%m-%d")
    assert set(x.faixa) == set(FAIXAS) and set(x.uso_h) == {"abertura (9:30)", "10:00"} and not x.duplicated(["tk", "gap_d"]).any()
    x["linha"] = np.arange(len(x)) + 2                              # linha na planilha original
    x["trimestre"] = pd.PeriodIndex(x.gap_d, freq="Q").astype(str)
    return x


def localizar(p: Painel, tk: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Coluna do painel em que o ticker negociava no pregão d (-1 se não houver)."""
    cod = {t: i for i, t in enumerate(p.tickers)}
    out = np.full(len(tk), -1)
    for i, (t, k) in enumerate(zip(tk, d)):
        j = np.flatnonzero(p.tk[k] == cod.get(t, -2))
        if len(j):
            out[i] = j[0]
    return out


# ------------------------------------------------------------------ papéis da planilha que não estavam no painel
def fora_do_painel(p: Painel, x: pd.DataFrame) -> list[str]:
    d = np.searchsorted(p.datas, x.gap_d.to_numpy(str))
    return sorted(x.tk[localizar(p, x.tk.to_numpy(), d) < 0].unique())


def estender(p: Painel, tickers: list[str]) -> Painel:
    """Acrescenta colunas para os tickers pedidos. Ficam fora do universo do protocolo (``eua`` falso)."""
    if not tickers:
        return p
    T, n, di = p.T, len(tickers), {d: k for k, d in enumerate(p.datas)}
    dia = universo.ler_diario(list(p.datas), pa.array(tickers, pa.string()))
    j = pd.Categorical(dia.ticker.astype(str), categories=tickers).codes
    A = {c: np.full((T, n), np.nan) for c in ("abertura", "maxima", "minima", "fechamento", "volume")}
    for c in A:
        A[c][dia.d, j] = dia[c]
    ext = np.full((T, n), np.nan)
    for k, t in enumerate(tickers):
        q = pq.read_table(BRUTOS / "intradiario" / f"{t}.parquet", columns=["data", "v_pre", "v_pos"]).to_pandas()
        q = q[q.data.isin(di)]
        ext[q.data.map(di), k] = q.v_pre + q.v_pos
    O, C = A["abertura"], A["fechamento"]
    dk, jk = np.nonzero(~np.isnan(C.T))[::-1]
    pr = pd.DataFrame(dict(id=jk, ticker=np.array(tickers)[jk], d=dk, abertura=O[dk, jk], fech=C[dk, jk]))
    pr["fech_ant"] = pr.groupby("id").fech.shift()
    ac, _ = ajustes.limpar_splits(ajustes.splits_brutos(di), pr[["id", "ticker", "d", "abertura", "fech_ant"]], di)
    R = np.ones((T, n))
    R[ac.d.to_numpy(int), ac.id.to_numpy(int)] = ac.razao.to_numpy(float)
    dv, _ = ajustes.dividendos(di, list(p.datas))
    dv = dv[dv.ticker.isin(tickers)].assign(j=lambda z: p.N + z.ticker.map({t: k for k, t in enumerate(tickers)}), tipo="dividendo")
    junta = lambda a, b: np.hstack([a, b.astype(a.dtype)])
    tem = ~np.isnan(C)
    return dataclasses.replace(
        p, ids=np.r_[p.ids, [f"ECT-{t}" for t in tickers]], O=junta(p.O, O), H=junta(p.H, A["maxima"]), L=junta(p.L, A["minima"]), C=junta(p.C, C),
        V=junta(p.V, A["volume"] - ext), V_dia=junta(p.V_dia, A["volume"]), M=junta(p.M, np.cumprod(R, axis=0)), listado=junta(p.listado, tem),
        eua=junta(p.eua, np.zeros((T, n))), tk=junta(p.tk, np.where(tem, len(p.tickers) + np.arange(n), -1)), tickers=np.r_[p.tickers, tickers],
        emp=junta(p.emp, np.full((T, n), -1)), nomes=np.r_[p.nomes, tickers], prov=pd.concat([p.prov, dv[p.prov.columns]], ignore_index=True))


# ------------------------------------------------------------------ preço no momento em que a nota podia ser usada
def baixar() -> None:
    """Barras de 30 minutos dos papéis fora do painel e os 5 primeiros minutos de cada evento (e do SPY)."""
    p, x = painel.carregar(), planilha()
    intradiario.baixar_lista([(t, "2022-09-01", "2026-12-24") for t in fora_do_painel(p, x)])
    abre = tabela().set_index("data").abre_ms
    q = x[["tk", "uso_d", "uso_h"]]
    q = pd.concat([q, q.assign(tk="SPY")]).drop_duplicates().reset_index(drop=True)
    if PRECOS.exists():
        velho = pd.read_parquet(PRECOS)
        q = q.merge(velho[["tk", "uso_d", "uso_h"]], how="left", indicator=True).query("_merge == 'left_only'").drop(columns="_merge")
    else:
        velho = None
    ms = abre.reindex(q.uso_d).to_numpy() + np.where(q.uso_h == "10:00", 30 * 60_000, 0)
    with ThreadPoolExecutor(32) as ex:
        r = pd.DataFrame(ex.map(lambda z: _um(z[0], z[1], int(z[2])), zip(q.tk, q.uso_d, ms)))
    if len(q):
        novo = pd.concat([q.reset_index(drop=True), r[["primeira", "atraso_min", "vwap5", "volume5"]]], axis=1)
        _gravar(pd.concat([velho, novo], ignore_index=True), PRECOS)
    print("preços na hora: baixados agora", len(q), "| total", len(pd.read_parquet(PRECOS)), flush=True)


# ------------------------------------------------------------------ base do estudo
@dataclasses.dataclass
class Estudo:
    pl: dict
    cfg: dict
    p: Painel
    ind: sinais.Indicadores
    m: Mercado
    ev: pd.DataFrame
    bl: Bloco


def primeira_abertura_util(uso: np.ndarray, uso_h: np.ndarray) -> np.ndarray:
    """Primeira abertura em que a nota já podia ser usada: no próprio dia se liberada às 9:30, no seguinte se às 10:00."""
    return uso + (uso_h == "10:00")


def classificar(p: Painel, ind: sinais.Indicadores, cfg: dict, g: np.ndarray, j: np.ndarray) -> pd.DataFrame:
    """Regras A, B, C, D e F no fechamento de G, sem filtro de liquidez. Falta de histórico vira valor ausente."""
    s, tol = cfg["sinais"], float(cfg["sinais"]["tolerancia_relativa"])
    c, R = (p.C * p.M)[g, j], ind.R20[g, j]
    s1, s2, rv = ind.SMA50[g, j], ind.SMA200[g, j], ind.RVOL[g, j]
    a14, ref, amp, efi = ind.ATR[g - 1, j], ind.ATR_ref[g, j], ind.AMP[g, j], ind.EFI[g, j]
    val = lambda cond, *xs: np.where(np.any([np.isnan(z) for z in xs], axis=0), np.nan, cond.astype(float))
    A = val(c > R * (1 + tol), R, c)
    d = pd.DataFrame(dict(
        A=A, B=A * val(sinais.passa_volume(rv, s["B"]["rvol_minimo"], tol), rv), C=A * val((c > s1 * (1 + tol)) & (c > s2 * (1 + tol)), s1, s2),
        D=A * val(sinais.passa_contracao(a14, ref, s["D"]["fator"], tol), a14, ref),
        F=A * val(sinais.passa_consolidacao(amp, efi, s["F"]["amplitude_maxima"], s["F"]["eficiencia_maxima"], tol), amp, efi)))
    d["resistencia"], d["rvol"], d["adv20"] = R / p.M[g, j], rv, ind.ADV[g, j]
    d["atr_pct"] = a14 / (p.C * p.M)[g - 1, j]
    abriu = (p.O * p.M)[g, j] > R * (1 + tol)
    d["formato"] = np.select([np.isnan(A), abriu & (A == 1), abriu, A == 1], ["sem histórico", "abriu acima e segurou", "abriu acima e devolveu", "rompeu durante o dia"], "não rompeu")
    return d


def montar() -> Estudo:
    pl, cfg, x, p = plano(), protocolo.ler(), planilha(), painel.carregar()
    novos = fora_do_painel(p, x)
    terminais.aplicar(p)
    p = estender(p, novos)
    ind = sinais.calcular(p, cfg)
    rf, _ = avaliacao.serie_rf(p.datas)
    x["g"], x["uso"] = (np.searchsorted(p.datas, x[c].to_numpy(str)) for c in ("gap_d", "uso_d"))
    x["j"] = localizar(p, x.tk.to_numpy(), x.g.to_numpy())
    assert (x.j >= 0).all() and (p.datas[x.g] == x.gap_d).all() and (p.datas[x.uso] == x.uso_d).all()
    x["e0"] = x.uso                                                 # compra na hora
    x["e1"] = np.maximum(x.g + 1, primeira_abertura_util(x.uso.to_numpy(), x.uso_h.to_numpy()))
    x = pd.concat([x, classificar(p, ind, cfg, x.g.to_numpy(), x.j.to_numpy())], axis=1)
    x["elegivel"] = ind.elegivel[x.g, x.j]
    Ca = p.C * p.M
    x["ret20_antes"] = (Ca[x.g - 1, x.j] / Ca[np.maximum(x.g - 21, 0), x.j]) - 1
    q = pd.read_parquet(PRECOS)
    x = x.merge(q.rename(columns=dict(vwap5="p0", primeira="p0_primeira", atraso_min="p0_atraso", volume5="p0_volume")), on=["tk", "uso_d", "uso_h"], how="left", validate="m:1")
    x = x.merge(q[q.tk == "SPY"][["uso_d", "uso_h", "vwap5"]].rename(columns=dict(vwap5="spy0")), on=["uso_d", "uso_h"], how="left", validate="m:1")
    x["p0"] = x.p0.fillna(x.p0_primeira)                            # sem negócio em 5 minutos: primeiro negócio em até 15
    x = x.sort_values(["g", "tk"], ignore_index=True)
    return Estudo(pl, cfg, p, ind, Mercado(p, ind, rf), x, Bloco("ect", int(x.g.min()), p.T - 1))


def vigencia(es: Estudo) -> np.ndarray:
    """Matriz pregão × papel com o índice do evento cuja nota valia naquele fechamento (-1 = nenhuma)."""
    v, n = np.full((es.p.T, es.p.N), -1, np.int32), es.pl["sinais_com_nota_vigente"]["vigencia_pregoes"]
    for i, g, e1, j in es.ev[["g", "e1", "j"]].itertuples(name=None):   # em ordem de data: a nota nova substitui a antiga
        v[max(g, e1 - 1):g + n + 1, j] = i
    return v


if __name__ == "__main__":
    dict(baixar=baixar)[sys.argv[1]]()
