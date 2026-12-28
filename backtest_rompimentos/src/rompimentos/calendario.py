"""Calendário da NYSE em horário de Nova York (abertura, fechamento e meias sessões)."""
from __future__ import annotations

from functools import lru_cache

import exchange_calendars as xc
import numpy as np
import pandas as pd

INICIO, FIM = "2021-12-29", "2026-12-24"


@lru_cache(maxsize=1)
def tabela(ini: str = INICIO, fim: str = FIM) -> pd.DataFrame:
    """Uma linha por pregão: abertura e fechamento oficiais em milissegundos UTC."""
    cal = xc.get_calendar("XNYS", start="2021-12-01", end="2026-12-31")
    ses = cal.sessions_in_range(ini, fim)
    sch = cal.schedule.loc[ses]

    def ms(s: pd.Series) -> np.ndarray:
        return (s.dt.tz_convert("UTC").dt.tz_localize(None).astype("datetime64[ms]").astype("int64")).to_numpy()

    out = pd.DataFrame({"data": [str(d.date()) for d in ses], "abre_ms": ms(sch["open"]), "fecha_ms": ms(sch["close"])})
    out["meia_sessao"] = (out.fecha_ms - out.abre_ms) < 6.4 * 3600_000
    return out


def pregoes_por_mes() -> pd.Series:
    """Total de pregões de cada mês inteiro (inclusive meses que a amostra cobre só em parte)."""
    cal = xc.get_calendar("XNYS", start="2021-12-01", end="2026-12-31")
    return pd.Series([str(d.date())[:7] for d in cal.sessions]).value_counts()
