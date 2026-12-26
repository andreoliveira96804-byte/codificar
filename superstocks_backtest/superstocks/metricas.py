"""Métricas de desempenho."""

from __future__ import annotations

import numpy as np
import pandas as pd


def metricas_capital(capital: pd.Series) -> dict[str, float]:
    """Métricas da curva de patrimônio (servem para a estratégia e para o Buy & Hold)."""
    retornos = capital.pct_change().dropna()
    anos = (capital.index[-1] - capital.index[0]).days / 365.25
    total = capital.iloc[-1] / capital.iloc[0]
    return {
        "retorno_total": total - 1,
        "cagr": total ** (1 / anos) - 1,
        "max_drawdown": (capital / capital.cummax() - 1).min(),
        "sharpe": retornos.mean() / retornos.std() * np.sqrt(252) if retornos.std() > 0 else np.nan,
    }


def metricas_trades(trades: pd.DataFrame) -> dict[str, float]:
    """Métricas por operação, em dinheiro e já líquidas de custos."""
    if trades.empty:
        return dict.fromkeys(("win_rate", "payoff", "profit_factor", "r_medio"), np.nan) | {"trades": 0, "em_aberto": 0}
    ganhos = trades.loc[trades["lucro"] > 0, "lucro"]
    perdas = -trades.loc[trades["lucro"] <= 0, "lucro"]
    return {
        "win_rate": len(ganhos) / len(trades),
        "payoff": ganhos.mean() / perdas.mean() if len(ganhos) and len(perdas) else np.nan,
        "profit_factor": ganhos.sum() / perdas.sum() if perdas.sum() > 0 else np.nan,
        "r_medio": trades["r"].mean(),
        "trades": len(trades),
        "em_aberto": int(trades["aberta"].sum()),
    }
