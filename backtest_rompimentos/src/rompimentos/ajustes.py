"""Eventos corporativos: desdobramentos, dividendos, distribuições e cisões.

Regras de limpeza (independentes de qualquer resultado de estratégia):
* fatores do tipo N/1000 são cisões que o fornecedor codificou como split: descartados aqui e
  tratados em ``config/cisoes.csv`` pelo valor da empresa-filha na data ex;
* split com razão de 10% ou mais só vale se explicar o salto de preço na abertura da data ex;
* dividendos idênticos repetidos no cadastro contam uma vez; moeda estrangeira é convertida.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from .caminhos import BRUTOS, EXTERNOS, RAIZ

SERIES_FX = {"CAD": ("DEXCAUS", True), "EUR": ("DEXUSEU", False), "GBP": ("DEXUSUK", False),
             "CHF": ("DEXSZUS", True), "NOK": ("DEXNOUS", True)}


def correcoes() -> dict:
    return yaml.safe_load((RAIZ / "config" / "correcoes_dados.yaml").read_text(encoding="utf-8"))


def splits_brutos(di: dict[str, int]) -> pd.DataFrame:
    a = pd.read_parquet(BRUTOS / "splits.parquet")[["ticker", "execution_date", "split_from", "split_to"]]
    b = pd.read_parquet(BRUTOS / "splits_v1.parquet")[["ticker", "execution_date", "split_from", "split_to"]]
    s = pd.concat([a, b]).drop_duplicates(["ticker", "execution_date"], keep="first")
    s["d"] = s.execution_date.map(di)
    s = s.dropna(subset=["d"]).astype({"d": int})
    s["razao"] = s.split_to / s.split_from
    return s[(s.razao > 0) & np.isfinite(s.razao)].reset_index(drop=True)


def limpar_splits(s: pd.DataFrame, precos: pd.DataFrame, di: dict[str, int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``precos``: id, ticker, d, abertura e fechamento anterior (mesmo id). Devolve aceitos e log."""
    cor = correcoes()
    falsos = {(x["ticker"], x["data"]): x["motivo"] for x in cor["splits_falsos"]}
    extra = pd.DataFrame([dict(ticker=x["ticker"], execution_date=x["data"], split_from=x["de"], split_to=x["para"],
                               d=di[x["data"]], razao=x["para"] / x["de"], manual=True) for x in cor["splits_ausentes"]])
    chaves = set(zip(extra.ticker, extra.execution_date))
    s = s[[k not in chaves for k in zip(s.ticker, s.execution_date)]]          # o lançamento manual substitui o do cadastro
    s = pd.concat([s.assign(manual=False), extra], ignore_index=True)
    certos = {(x["ticker"], x["data"]) for x in cor["splits_confirmados"]}
    m = s.merge(precos, on=["ticker", "d"], how="inner")
    r = np.log(m.abertura / m.fech_ant)
    explica = (np.log(m.abertura / m.fech_ant * m.razao).abs() < r.abs()) | r.isna()
    cisao = m.split_from.isin([100, 1000]) & (m.split_to % m.split_from != 0) & (m.split_to > m.split_from)
    falso = [falsos.get(k) for k in zip(m.ticker, m.execution_date)]
    pequeno = np.log(m.razao).abs() < 0.0953
    explica |= np.array([k in certos for k in zip(m.ticker, m.execution_date)])
    motivo = np.where(m.manual, "incluido_manualmente", np.where(cisao, "cisao_codificada_como_split",
                      np.where([f is not None for f in falso], "warrants_codificados_como_split",
                               np.where(pequeno | explica, "aceito", "nao_explica_o_preco"))))
    m["status"] = motivo
    aceitos = m[m.status.isin(["aceito", "incluido_manualmente"])]
    return aceitos[["id", "ticker", "d", "razao"]].reset_index(drop=True), m


def cambio(moeda: str, datas: pd.Series) -> pd.Series:
    """US$ por unidade da moeda, com o último valor disponível até a data."""
    if moeda == "ILS":                       # sem série diária no FRED; aproximação documentada
        return pd.Series(1 / 3.6, index=datas.index)
    nome, por_dolar = SERIES_FX[moeda]
    f = pd.read_csv(EXTERNOS / f"{nome}.csv", na_values=".")
    f.columns = ["data", "v"]
    f = f.dropna()
    pos = np.searchsorted(f.data.to_numpy(), datas.to_numpy(), side="right") - 1
    v = f.v.to_numpy(float)[pos]
    return pd.Series(1 / v if por_dolar else v, index=datas.index)


def dividendos(di: dict[str, int], ses: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Proventos em dinheiro por ação (US$), por ticker e data ex, com data de pagamento."""
    d = pd.read_parquet(BRUTOS / "dividendos.parquet")
    d = d[(d.cash_amount > 0) & d.ex_dividend_date.between(ses[0], ses[-1])].copy()
    antes = len(d)
    d["pay_date"] = d.pay_date.fillna("")
    d = d.drop_duplicates(["ticker", "ex_dividend_date", "cash_amount", "dividend_type", "pay_date"])
    repetidos = antes - len(d)
    for x in correcoes()["datas_ex_corrigidas"]:
        d.loc[(d.ticker == x["ticker"]) & (d.ex_dividend_date == x["de"]), "ex_dividend_date"] = x["para"]
    # data ex fora de pregão: vale o pregão seguinte
    pos = np.searchsorted(np.array(ses), d.ex_dividend_date.to_numpy(str))
    d["d"] = np.minimum(pos, len(ses) - 1)
    d["valor"] = d.cash_amount.astype(float)
    for moeda in d.currency.unique():
        if moeda != "USD" and (moeda in SERIES_FX or moeda == "ILS"):
            k = d.currency == moeda
            d.loc[k, "valor"] = d.loc[k, "cash_amount"] * cambio(moeda, d.loc[k, "ex_dividend_date"])
    d = d[d.currency.isin(["USD", "ILS", *SERIES_FX])]
    extra = pd.DataFrame([dict(ticker=x["ticker"], d=di[x["data"]], valor=float(x["valor"]), currency="USD",
                               pay_date="", dividend_type="MANUAL") for x in correcoes()["distribuicoes_ausentes"]])
    d = pd.concat([d, extra], ignore_index=True)
    pagto = d.pay_date.where(d.pay_date != "", None)
    pg = np.searchsorted(np.array(ses), pagto.fillna("").to_numpy(str))
    d["d_pagto"] = np.where(pagto.isna(), d.d, np.maximum(pg, d.d))
    log = pd.DataFrame([dict(evento="dividendos_repetidos_removidos", qtd=repetidos)])
    return d[["ticker", "d", "d_pagto", "valor", "currency", "dividend_type"]], log


def cisoes(di: dict[str, int], abertura_em) -> pd.DataFrame:
    """Valor em US$ por ação da mãe: razão × primeira abertura regular da filha na data ex ou depois."""
    c = pd.read_csv(RAIZ / "config" / "cisoes.csv")
    linhas = []
    for r in c.itertuples():
        d = di[r.data_ex]
        preco, dp = abertura_em(r.filha, d)
        linhas.append(dict(ticker_antes=r.mae_antes, ticker_depois=r.mae_depois, filha=r.filha, d=d, razao=r.razao,
                           preco_filha=preco, d_preco=dp, valor=r.razao * preco))
    return pd.DataFrame(linhas)
