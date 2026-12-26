"""Passo 1: preços diários da bolsa inteira, dividendos, desdobramentos e cadastro histórico.

Por que "a bolsa inteira em cada dia"? Porque assim entram também as empresas que depois
quebraram ou foram compradas. Olhar só quem existe hoje inflaria os resultados
(viés de sobrevivência).

Duas fontes de preço: Massive (de 27/12/2021 em diante, limite de 5 anos do plano usado) e a base
pública DoltHub post-no-preference/stocks (2018 a 2021).
"""
from __future__ import annotations

import argparse
import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
import requests

from comum import DADOS, DOLTHUB, MASSIVE, paginar, pedir_json, sessao_massive

_local = threading.local()


def ses():
    if not hasattr(_local, "s"):
        _local.s = sessao_massive()
    return _local.s


def dia_util(d: dt.date) -> bool:
    return d.weekday() < 5


def baixar_dia(dia: dt.date, ajustado: bool) -> str:
    pasta = DADOS / "precos" / ("ajustado" if ajustado else "bruto")
    arq = pasta / f"{dia}.parquet"
    if arq.exists():
        return "cache"
    d = pedir_json(
        ses(),
        f"{MASSIVE}/v2/aggs/grouped/locale/us/market/stocks/{dia}",
        {"adjusted": str(ajustado).lower()},
    )
    linhas = d.get("results") or []
    df = pd.DataFrame(linhas, columns=["T", "o", "h", "l", "c", "v", "vw", "n"])
    df.columns = ["ticker", "abertura", "maxima", "minima", "fechamento", "volume", "vwap", "negocios"]
    for c in df.columns[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    df.to_parquet(arq, index=False)
    return "ok" if len(df) else "sem pregão"


def baixar_cadastro(dia: dt.date) -> str:
    """Quem estava listado nesse dia, com CIK e FIGI válidos na época."""
    arq = DADOS / "cadastro" / f"{dia}.parquet"
    if arq.exists():
        return "cache"
    linhas = paginar(ses(), "/v3/reference/tickers", {"market": "stocks", "date": str(dia), "limit": 1000})
    df = pd.DataFrame(linhas)
    cols = ["ticker", "name", "type", "primary_exchange", "cik", "composite_figi", "share_class_figi"]
    df = df.reindex(columns=cols)
    df.to_parquet(arq, index=False)
    return "ok"


def baixar_eventos(nome: str, caminho: str, campo_data: str, ini: dt.date, fim: dt.date) -> str:
    arq = DADOS / "eventos" / f"{nome}_{ini}.parquet"
    if arq.exists():
        return "cache"
    linhas = paginar(
        ses(), caminho,
        {f"{campo_data}.gte": str(ini), f"{campo_data}.lte": str(fim), "limit": 1000, "sort": campo_data, "order": "asc"},
    )
    pd.DataFrame(linhas).to_parquet(arq, index=False)
    return "ok"


def baixar_dolthub(ini: dt.date, fim: dt.date) -> str:
    """Preços brutos de 2018 a 2021. O arquivo é um só e vem em ordem de data: lê em fluxo e para
    quando passa do fim, sem baixar o resto."""
    arq = DADOS / "dolthub" / "ohlcv.parquet"
    if arq.exists():
        return "cache"
    tipos = {"date": pa.date32(), "act_symbol": pa.string(), "close": pa.float64(), "volume": pa.float64()}
    parte = arq.with_suffix(".parte")
    with requests.get(DOLTHUB, stream=True, timeout=300) as r:
        r.raise_for_status()
        r.raw.decode_content = True
        leitor = pacsv.open_csv(r.raw, read_options=pacsv.ReadOptions(block_size=1 << 23),
                                convert_options=pacsv.ConvertOptions(include_columns=list(tipos), column_types=tipos))
        esquema = pa.schema([("data", pa.timestamp("s")), ("ticker", pa.string()), ("fechamento", pa.float64()), ("volume", pa.float64())])
        with pq.ParquetWriter(parte, esquema) as w:
            for lote in leitor:
                d = lote.column("date")
                t = pa.table([d.cast(pa.timestamp("s")), *lote.columns[1:]], schema=esquema)
                w.write_table(t.filter(pc.and_(pc.greater_equal(d, pa.scalar(ini)), pc.less_equal(d, pa.scalar(fim)))))
                if pc.min(d).as_py() > fim:
                    break
    parte.rename(arq)
    return "ok"


def executar(tarefas, trabalhadores: int, rotulo: str) -> None:
    conta: dict[str, int] = {}
    with ThreadPoolExecutor(trabalhadores) as ex:
        futuros = [ex.submit(f, *a) for f, a in tarefas]
        for i, fu in enumerate(as_completed(futuros), 1):
            r = fu.result()
            conta[r] = conta.get(r, 0) + 1
            if i % 250 == 0:
                print(f"[{rotulo}] {i}/{len(futuros)} {conta}", flush=True)
    print(f"[{rotulo}] concluído {conta}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--inicio", default="2021-12-27")
    ap.add_argument("--fim", default=str(dt.date.today() - dt.timedelta(days=1)))
    ap.add_argument("--so", choices=["ajustado", "bruto", "cadastro", "eventos", "dolthub"])
    a = ap.parse_args()
    ini, fim = dt.date.fromisoformat(a.inicio), dt.date.fromisoformat(a.fim)
    for p in ("precos/ajustado", "precos/bruto", "cadastro", "eventos", "dolthub"):
        (DADOS / p).mkdir(parents=True, exist_ok=True)
    if a.so == "dolthub":
        print("[dolthub]", baixar_dolthub(ini, fim))
        raise SystemExit
    dias = [ini + dt.timedelta(n) for n in range((fim - ini).days + 1)]
    uteis = [d for d in dias if dia_util(d)]

    if a.so in (None, "ajustado"):
        executar([(baixar_dia, (d, True)) for d in uteis], 8, "ajustado")
    if a.so in (None, "bruto"):
        executar([(baixar_dia, (d, False)) for d in uteis], 8, "bruto")
    if a.so in (None, "cadastro"):
        # última data útil de cada mês + primeira e última data do período
        ult = pd.Series(uteis).groupby([d.strftime("%Y-%m") for d in uteis]).max().tolist()
        executar([(baixar_cadastro, (d,)) for d in sorted(set(ult) | {uteis[0]})], 6, "cadastro")
    if a.so in (None, "eventos"):
        meses = pd.period_range(ini, fim, freq="M")
        t = []
        for m in meses:
            i0, f0 = m.start_time.date(), m.end_time.date()
            t.append((baixar_eventos, ("dividendos", "/v3/reference/dividends", "ex_dividend_date", i0, f0)))
            t.append((baixar_eventos, ("desdobramentos", "/v3/reference/splits", "execution_date", i0, f0)))
        executar(t, 6, "eventos")
