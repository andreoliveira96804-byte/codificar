"""Médias móveis, ATR e barras semanais. Nada aqui enxerga o futuro."""

from __future__ import annotations

import pandas as pd


def media_movel(serie: pd.Series, periodo: int, tipo: str) -> pd.Series:
    """EMA (média exponencial, dá mais peso ao preço recente) ou SMA (média simples)."""
    if tipo == "EMA":
        return serie.ewm(span=periodo, adjust=False, min_periods=periodo).mean()
    return serie.rolling(periodo).mean()


def atr(diario: pd.DataFrame, periodo: int) -> pd.Series:
    """ATR (Average True Range): oscilação média diária, com a suavização de Wilder."""
    anterior = diario["Close"].shift(1)
    amplitude = pd.concat(
        [
            diario["High"] - diario["Low"],
            (diario["High"] - anterior).abs(),
            (diario["Low"] - anterior).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return amplitude.ewm(alpha=1 / periodo, adjust=False, min_periods=periodo).mean()


def fim_das_semanas(calendario: pd.DatetimeIndex) -> pd.Series:
    """Último pregão de cada semana já encerrada (quinta-feira, se a sexta for feriado)."""
    semanas = calendario.to_period("W-FRI")
    fim = pd.Series(calendario, index=semanas).groupby(level=0).last()
    if calendario[-1].weekday() != 4:  # os dados acabam no meio da semana: ela ainda não fechou
        fim = fim.iloc[:-1]
    return fim


def barras_semanais(diario: pd.DataFrame, calendario: pd.DatetimeIndex) -> pd.DataFrame:
    """Barras semanais indexadas pelo ÚLTIMO PREGÃO da semana, só com semanas encerradas.

    Esse rótulo é a principal defesa contra look-ahead: ao projetar a barra no diário com
    preenchimento para a frente, segunda a quinta enxergam a semana passada, e a semana T só
    aparece no fechamento do seu último pregão.
    """
    resumo = {
        "Open": ("Open", "first"), "High": ("High", "max"), "Low": ("Low", "min"),
        "Close": ("Close", "last"), "Volume": ("Volume", "sum"),
    }  # fmt: skip
    resumo |= {c: (c, "max") for c in ("salto_dia", "gap", "volume_rel_dia") if c in diario}
    semanal = diario.groupby(diario.index.to_period("W-FRI")).agg(**resumo)
    semanal["fim"] = fim_das_semanas(calendario).reindex(semanal.index)
    return semanal[semanal["fim"] <= diario.index[-1]].set_index("fim")
