"""Quem é emissor dos EUA em cada data, pelo tipo de relatório periódico entregue à SEC.

SEC = Securities and Exchange Commission (a comissão de valores mobiliários dos EUA).
* 10-K (anual) e 10-Q (trimestral): formulários de emissor doméstico;
* 20-F e 40-F (anuais) e 6-K (avulso): formulários de emissor estrangeiro;
* N-CSR e N-CSRS: relatórios de fundo de investimento registrado (fundos fechados que o
  fornecedor às vezes classifica como ação ordinária).

Em cada pregão t vale o último relatório periódico entregue ANTES de t. Sem nenhum relatório
periódico anterior: estrangeiro se já entregou 6-K; caso contrário, tratado como doméstico
(ex.: bancos que reportam ao regulador bancário, como First Republic e Signature).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .baixar import _gravar
from .caminhos import BRUTOS
from .massive import paginar

ARQ = BRUTOS / "arquivamentos_sec.parquet"
DOMESTICOS = ("10-K", "10-K/A", "10-KT", "10-Q", "10-Q/A", "10-QT")
ESTRANGEIROS = ("20-F", "20-F/A", "40-F", "40-F/A")
AVULSO = ("6-K",)
FUNDOS = ("N-CSR", "N-CSRS")


def baixar(ini: str = "2020-01-01", fim: str = "2026-12-24", n: int = 12) -> None:
    meses = pd.period_range(ini, fim, freq="M")
    tarefas = [(f, str(m.start_time.date()), str(m.end_time.date())) for m in meses for f in DOMESTICOS + ESTRANGEIROS + AVULSO + FUNDOS]

    def um(x):
        f, a, b = x
        q = list(paginar("/stocks/filings/vX/index", {"form_type": f, "filing_date.gte": a, "filing_date.lte": b, "limit": 10000}))
        return pd.DataFrame(q, columns=["cik", "form_type", "filing_date"]) if q else None

    with ThreadPoolExecutor(n) as ex:
        out = pd.concat([z for z in ex.map(um, tarefas) if z is not None], ignore_index=True).drop_duplicates()
    _gravar(out, ARQ)
    print("arquivamentos", len(out), out.filing_date.min(), out.filing_date.max())


def matriz(datas: np.ndarray, emp: np.ndarray, empresas: np.ndarray) -> tuple[np.ndarray, pd.DataFrame]:
    """``emp``: código da empresa por (pregão, papel). Devolve booleano 'emissor operacional dos EUA' e resumo por empresa."""
    a = pd.read_parquet(ARQ)
    a = a[a.cik.isin(set(empresas))]
    # entregue até a véspera (data de entrega < t): índice do primeiro pregão em que é conhecido
    a["d"] = np.searchsorted(datas, a.filing_date.to_numpy(str), side="right")
    a["classe"] = np.where(a.form_type.isin(DOMESTICOS), 1, np.where(a.form_type.isin(ESTRANGEIROS), -1, np.where(a.form_type.isin(FUNDOS), -2, 0)))
    T, cod = len(datas), {c: k for k, c in enumerate(empresas)}
    est = np.ones((T, len(empresas)), bool)
    linhas = []
    for c, g in a.groupby("cik"):
        g = g.sort_values(["filing_date", "classe"])
        k = cod[c]
        s6 = g[g.classe == 0].d
        if len(s6):
            est[min(s6.min(), T):, k] = False
        per = g[g.classe != 0]
        for d, cl in zip(per.d, per.classe):
            est[min(d, T):, k] = cl == 1
        linhas.append(dict(cik=c, domesticos=int((g.classe == 1).sum()), estrangeiros=int((g.classe == -1).sum()), fundos=int((g.classe == -2).sum()), avulsos=int((g.classe == 0).sum())))
    e = np.where(emp >= 0, emp, 0)
    return est[np.arange(T)[:, None], e] | (emp < 0), pd.DataFrame(linhas)


if __name__ == "__main__":
    baixar()
