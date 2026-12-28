"""Coleta de dados em lotes, com cache em Parquet (um arquivo por dia ou por ativo).

Uso:  python -m rompimentos.baixar diario|referencia|eventos|externos|intradiario
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

import pandas as pd

from .caminhos import BRUTOS, EXTERNOS
from .massive import NaoAutorizado, obter, paginar


def _dias_uteis(ini: date, fim: date) -> list[date]:
    n = (fim - ini).days + 1
    return [d for d in (ini + timedelta(k) for k in range(n)) if d.weekday() < 5]


def _gravar(df: pd.DataFrame, destino) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(destino)


def baixar_diario_dia(d: date, otc: bool = False) -> str:
    pasta = BRUTOS / ("diario_otc" if otc else "diario")
    destino = pasta / f"{d}.parquet"
    if destino.exists():
        return "cache"
    p = {"adjusted": "false", "include_otc": "true" if otc else "false"}
    try:
        j = obter(f"/v2/aggs/grouped/locale/us/market/stocks/{d}", p)
    except NaoAutorizado:
        return "sem_cobertura"
    linhas = j.get("results") or []
    if not linhas:
        return "sem_pregao"
    df = pd.DataFrame(linhas).rename(columns={"T": "ticker", "v": "volume", "vw": "vwap", "o": "abertura",
                                              "h": "maxima", "l": "minima", "c": "fechamento",
                                              "t": "ts_ms", "n": "negocios"})
    if otc:  # guarda apenas os papéis de balcão (OTC); os listados já estão em diario/
        df = df[df["otc"].fillna(False).astype(bool)].drop(columns="otc")
    _gravar(df, destino)
    return "ok"


def _paralelo(fn, itens, n: int, rotulo: str) -> dict[str, int]:
    cont: dict[str, int] = {}
    t0 = time.time()
    with ThreadPoolExecutor(n) as ex:
        fut = {ex.submit(fn, x): x for x in itens}
        for k, f in enumerate(as_completed(fut), 1):
            r = f.result()
            cont[r] = cont.get(r, 0) + 1
            if k % max(1, len(fut) // 10) == 0:
                print(f"{rotulo}: {k}/{len(fut)} {time.time() - t0:.0f}s {cont}", flush=True)
    return cont


def diario(ini: date, fim: date, otc: bool = False, n: int = 16) -> None:
    dias = _dias_uteis(ini, fim)
    print(_paralelo(lambda d: baixar_diario_dia(d, otc), dias, n, "diario_otc" if otc else "diario"))


def baixar_referencia_dia(d: str, tipos: tuple[str, ...] = ("CS", "OS")) -> str:
    """Universo vigente na data ``d`` (ponto a ponto no tempo), por tipo de ativo."""
    destino = BRUTOS / "referencia" / f"{d}.parquet"
    if destino.exists():
        return "cache"
    linhas = []
    for tipo in tipos:
        linhas += list(paginar("/v3/reference/tickers", {"market": "stocks", "type": tipo, "active": "true",
                                                         "date": d, "limit": 1000, "sort": "ticker"}))
    if not linhas:
        return "vazio"
    df = pd.DataFrame(linhas)
    cols = ["ticker", "name", "type", "primary_exchange", "cik", "composite_figi", "share_class_figi",
            "currency_name", "last_updated_utc"]
    _gravar(df.reindex(columns=cols), destino)
    return "ok"


def sessoes_baixadas() -> list[str]:
    return sorted(p.stem for p in (BRUTOS / "diario").glob("*.parquet"))


def referencia(n: int = 24) -> None:
    print(_paralelo(baixar_referencia_dia, sessoes_baixadas(), n, "referencia"))


def _por_mes(caminho: str, campo: str, extra: dict) -> pd.DataFrame:
    """Baixa uma tabela de eventos fatiada por mês, em paralelo (paginação sequencial é lenta)."""
    meses = pd.period_range("2021-12", "2027-01", freq="M")

    def um(m: pd.Period) -> list[dict]:
        p = {f"{campo}.gte": str(m.start_time.date()), f"{campo}.lte": str(m.end_time.date()), **extra}
        return list(paginar(caminho, p))

    with ThreadPoolExecutor(12) as ex:
        linhas = [x for bloco in ex.map(um, meses) for x in bloco]
    return pd.DataFrame(linhas).drop_duplicates("id").sort_values([campo, "ticker"]).reset_index(drop=True)


def eventos(tabela: str) -> None:
    """Desdobramentos, dividendos ou cadastro de deslistados (tabela completa da janela)."""
    destino = BRUTOS / f"{tabela}.parquet"
    if not destino.exists():
        if tabela == "splits":
            df = _por_mes("/v3/reference/splits", "execution_date", {"limit": 1000})
        elif tabela == "splits_v1":
            df = _por_mes("/stocks/v1/splits", "execution_date", {"limit": 5000})
        elif tabela == "dividendos":
            df = _por_mes("/v3/reference/dividends", "ex_dividend_date", {"limit": 1000})
        elif tabela == "deslistados":
            df = pd.DataFrame(x for t in ("CS", "OS") for x in paginar(
                "/v3/reference/tickers", {"market": "stocks", "type": t, "active": "false",
                                          "limit": 1000, "sort": "ticker"}))
        _gravar(df, destino)
    print(tabela, len(pd.read_parquet(destino)), flush=True)


EXTERNAS = {
    "F-F_Research_Data_Factors_daily": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip",
    "F-F_Research_Data_Factors": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_CSV.zip",
    "F-F_Momentum_Factor_daily": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Momentum_Factor_daily_CSV.zip",
    "VIX_History": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
    **{s: f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}" for s in ("DEXCAUS", "DEXUSEU", "DEXUSUK", "DEXSZUS", "DEXNOUS", "DTB4WK")},
}


def externos() -> None:
    """Fatores e RF (Kenneth French), VIX (CBOE), câmbio e T-bill (FRED)."""
    import io
    import zipfile

    import requests
    EXTERNOS.mkdir(parents=True, exist_ok=True)
    for nome, url in EXTERNAS.items():
        destino = EXTERNOS / f"{nome}.csv"
        if destino.exists():
            continue
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        corpo = r.content
        if url.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(corpo)) as z:
                corpo = z.read(z.namelist()[0])
        destino.write_bytes(corpo)
        print(nome, len(corpo), flush=True)


if __name__ == "__main__":
    etapa = sys.argv[1]
    if etapa == "diario":
        diario(date(2021, 12, 28), date(2026, 12, 24))
    elif etapa == "diario_otc":
        diario(date(2021, 12, 28), date(2026, 12, 24), otc=True)
    elif etapa == "referencia":
        referencia()
    elif etapa == "eventos":
        eventos(sys.argv[2])
    elif etapa == "externos":
        externos()
