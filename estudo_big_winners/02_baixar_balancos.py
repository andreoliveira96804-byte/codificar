"""Passo 2: balanços oficiais da SEC, exatamente como foram publicados.

A SEC publica, por trimestre, um pacote com todos os números dos balanços entregues.
Cada linha traz a data de entrega ("filed"). É isso que impede o erro mais comum em
backtests: usar um número antes de ele existir (viés de antecipação, "look-ahead").
"""
from __future__ import annotations

import argparse
import datetime as dt
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from comum import DADOS, SEC_ZIP, sessao_sec

# Cada empresa pode rotular "receita" de um jeito. Estes são os rótulos (tags) de receita total.
TAGS_RECEITA = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "SalesRevenueServicesNet",
    "RevenuesNetOfInterestExpense",
    "RealEstateRevenueNet",
    "HealthCareOrganizationRevenue",
    "HealthCareOrganizationRevenueNetOfPatientServiceRevenueProvisions",
    "OilAndGasRevenue",
    "ElectricUtilityRevenue",
    "RegulatedAndUnregulatedOperatingRevenue",
    "RevenueMineralSales",
    "ContractsRevenue",
    "LicensesRevenue",
    "RoyaltyRevenue",
    "OperatingLeaseLeaseIncome",
    "OperatingLeasesIncomeStatementLeaseRevenue",
]
TAGS_LUCRO = ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"]
TAGS_OPERACIONAL = ["OperatingIncomeLoss"]
TAGS_LPA = ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"]
TAGS_ACOES = [
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "EntityCommonStockSharesOutstanding",
    "CommonStockSharesOutstanding",
]
TODAS = TAGS_RECEITA + TAGS_LUCRO + TAGS_OPERACIONAL + TAGS_LPA + TAGS_ACOES
FORMAS = {"10-Q", "10-K", "10-KT", "10-QT"}  # entregas originais; retificações (/A) saem depois


def baixar(tri: str) -> None:
    arq = DADOS / "sec" / f"{tri}.zip"
    if arq.exists():
        return
    parte = arq.with_suffix(".zip.part")
    with sessao_sec().get(SEC_ZIP.format(tri=tri), stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(parte, "wb") as f:
            for bloco in r.iter_content(1 << 20):
                f.write(bloco)
    parte.rename(arq)


def _ler(z: zipfile.ZipFile, nome: str, tipos: dict, filtro, quebradas: list | None = None) -> pa.Table:
    partes = []

    def linha_quebrada(linha):
        # Alguns fundos põem TABs dentro do nome do segmento e quebram a linha.
        # Pulamos, mas guardamos as que citam uma tag de interesse para conferência.
        if quebradas is not None:
            campos = (linha.text or "").split("\t")
            quebradas.append(len(campos) > 1 and campos[1] in TODAS)
        return "skip"

    with z.open(nome) as h:
        leitor = pacsv.open_csv(
            h,
            read_options=pacsv.ReadOptions(block_size=1 << 24),
            parse_options=pacsv.ParseOptions(
                delimiter="\t", quote_char=False, invalid_row_handler=linha_quebrada
            ),
            convert_options=pacsv.ConvertOptions(
                include_columns=list(tipos), column_types=tipos, strings_can_be_null=True, null_values=[""]
            ),
        )
        for lote in leitor:
            t = pa.Table.from_batches([lote])
            m = filtro(t)
            if m is not None:
                t = t.filter(m)
            if t.num_rows:
                partes.append(t)
    return pa.concat_tables(partes)


def extrair(tri: str) -> str:
    saida = DADOS / "balancos" / f"{tri}.parquet"
    if saida.exists():
        return f"{tri} cache"
    s, i32, f64 = pa.string(), pa.int32(), pa.float64()
    quebradas: list[bool] = []
    with zipfile.ZipFile(DADOS / "sec" / f"{tri}.zip") as z:
        sub = _ler(
            z, "sub.txt",
            {"adsh": s, "cik": pa.int64(), "name": s, "sic": s, "form": s, "period": i32, "fy": s, "fp": s,
             "filed": i32, "accepted": s},
            lambda t: pc.is_in(t["form"], pa.array(sorted(FORMAS))),
        ).to_pandas()
        tags = pa.array(TODAS)
        num = _ler(
            z, "num.txt",
            {"adsh": s, "tag": s, "ddate": i32, "qtrs": i32, "uom": s, "segments": s, "coreg": s, "value": f64},
            # só o total consolidado: sem abertura por segmento e sem subsidiária separada
            lambda t: pc.and_(
                pc.is_in(t["tag"], tags), pc.and_(pc.is_null(t["segments"]), pc.is_null(t["coreg"]))
            ),
            quebradas,
        ).to_pandas()
        pre = _ler(
            z, "pre.txt", {"adsh": s, "tag": s, "stmt": s, "line": i32},
            lambda t: pc.and_(pc.is_in(t["tag"], tags), pc.is_in(t["stmt"], pa.array(["IS", "CI"]))),
        ).to_pandas()
    num = num.drop(columns=["segments", "coreg"])
    num = num[num["uom"].isin(["USD", "USD/shares", "shares"]) & num["value"].notna()]
    na_dre = pre.groupby(["adsh", "tag"], as_index=False)["line"].min()
    df = num.merge(sub, on="adsh").merge(na_dre, on=["adsh", "tag"], how="left")
    df["na_dre"] = df["line"].notna()
    df.drop(columns="line").to_parquet(saida, index=False)
    return (f"{tri} ok {len(df):,} linhas, {df.adsh.nunique():,} balanços | "
            f"linhas quebradas: {len(quebradas)}, com tag de interesse: {sum(quebradas)}")


def trimestres(ini: str, fim: str) -> list[str]:
    return [f"{p.year}q{p.quarter}" for p in pd.period_range(ini.upper(), fim.upper(), freq="Q")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--inicio", default="2018q1")
    ap.add_argument("--fim", default=None, help="último trimestre já publicado pela SEC")
    a = ap.parse_args()
    if a.fim is None:
        p = pd.Period(dt.date.today(), freq="Q") - 1
        a.fim = f"{p.year}q{p.quarter}"
    for p in ("sec", "balancos"):
        (DADOS / p).mkdir(parents=True, exist_ok=True)
    tris = trimestres(a.inicio, a.fim)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(baixar, tris))
    with ProcessPoolExecutor(4) as ex:
        for r in ex.map(extrair, tris):
            print(r, flush=True)
