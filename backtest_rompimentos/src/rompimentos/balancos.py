"""Receita e lucro trimestrais das empresas, dos dados abertos da SEC, cada número com o dia em que foi publicado.

Um balanço só vale a partir do dia do arquivamento. O quarto trimestre não é publicado sozinho: é o ano menos os nove meses.
"""
from __future__ import annotations

import gzip
import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .caminhos import DADOS

ARQUIVO = DADOS / "brutos" / "balancos_sec.parquet"
RECEITA = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense", "SalesRevenueNet")
LUCRO = ("NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic")
CAMPOS = dict(receita=RECEITA, lucro=LUCRO)
_trava, _proximo = threading.Lock(), [0.0]


def _pedir(cik: str) -> list[dict]:
    """Fatos de uma empresa. Sem balanço na SEC (404) devolve lista vazia."""
    for n in range(5):
        with _trava:                                                # no máximo 7 pedidos por segundo; o limite da SEC é 10
            espera = max(0.0, _proximo[0] - time.monotonic())
            _proximo[0] = max(_proximo[0], time.monotonic()) + 1 / 7
        time.sleep(espera)
        try:
            r = urllib.request.Request(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers={"User-Agent": "research-client", "Accept-Encoding": "gzip"})
            b = urllib.request.urlopen(r, timeout=60).read()
            f = json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).get("facts", {}).get("us-gaap", {})
            return [dict(cik=cik, campo=c, conta=k, ini=x["start"], fim=x["end"], valor=float(x["val"]), publicado=x["filed"])
                    for c, contas in CAMPOS.items() for k in contas for x in f.get(k, {}).get("units", {}).get("USD", []) if "start" in x and x["end"] >= "2020-06-01"]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            erro = e
        except (urllib.error.URLError, OSError, ValueError) as e:
            erro = e
        time.sleep(2 ** n)
    raise RuntimeError(f"{cik}: {erro}")


def baixar(ciks: list[str]) -> pd.DataFrame:
    with ThreadPoolExecutor(8) as ex:
        x = pd.DataFrame([r for xs in ex.map(_pedir, ciks) for r in xs])
    x.to_parquet(ARQUIVO, index=False)
    return x


def trimestres(x: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por conta, trimestre e publicação: os trimestres diretos e o quarto por diferença."""
    x = x.drop_duplicates(["cik", "campo", "conta", "ini", "fim", "publicado"], keep="last").copy()
    x["dias"] = (pd.to_datetime(x.fim) - pd.to_datetime(x.ini)).dt.days
    k = ["cik", "campo", "conta"]
    tri = x[x.dias.between(80, 100)]
    ano, nove = x[x.dias.between(350, 380)], x[x.dias.between(260, 290)]
    q = ano.merge(nove[k + ["ini", "fim", "valor", "publicado"]], on=k + ["ini"], suffixes=("", "_9m"))
    q = q[q.publicado_9m <= q.publicado].sort_values("publicado_9m").drop_duplicates(k + ["ini", "fim", "publicado"], keep="last")
    q["valor"] -= q.valor_9m
    q["dias"] = (pd.to_datetime(q.fim) - pd.to_datetime(q.fim_9m)).dt.days
    c = k + ["fim", "publicado", "valor"]
    r = pd.concat([q.loc[q.dias.between(80, 105), c], tri[c]])       # se houver os dois, fica o publicado diretamente
    return r.drop_duplicates(k + ["fim", "publicado"], keep="last").sort_values(k + ["publicado", "fim"], ignore_index=True)


def crescimento(t: pd.DataFrame) -> pd.DataFrame:
    """O que se sabia após cada publicação: último trimestre, o mesmo um ano antes e o crescimento do trimestre anterior a ele."""
    out = []
    for (cik, campo), g in t.groupby(["cik", "campo"], sort=False):
        ordem = {c: i for i, c in enumerate(CAMPOS[campo])}
        g = g.assign(f=pd.to_datetime(g.fim).to_numpy("datetime64[D]").astype(int))
        por_dia = {d: list(zip(z.conta, z.f, z.fim, z.valor)) for d, z in g.groupby("publicado")}
        sabe: dict[str, dict[int, tuple]] = {}
        for d in sorted(por_dia):
            for c, f, fim, v in por_dia[d]:
                sabe.setdefault(c, {})[f] = (fim, v)
            melhor = None
            for c, s in sabe.items():
                fs = sorted(s, reverse=True)
                par = lambda f: next((s[b][1] for b in fs if 350 <= f - b <= 380), None)
                a = par(fs[0])
                if a is None:
                    continue
                ant = next((b for b in fs if 75 <= fs[0] - b <= 110), None)
                w = (fs[0], -ordem[c], s[fs[0]][0], s[fs[0]][1], a, None if ant is None else s[ant][1], None if ant is None else par(ant), c)
                if melhor is None or w[:2] > melhor[:2]:
                    melhor = w
            if melhor:
                out.append((cik, campo, d, *melhor[2:]))
    return pd.DataFrame(out, columns=["cik", "campo", "publicado", "fim", "atual", "ano_antes", "anterior", "anterior_ano_antes", "conta"]).astype(dict.fromkeys(("atual", "ano_antes", "anterior", "anterior_ano_antes"), float))


def taxa(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Crescimento a/b − 1. Base zero ou negativa: infinito se virou lucro, −1 se não."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.where(b > 0, a / b - 1, np.where(a > 0, np.inf, -1.0))
    return np.where(np.isnan(a) | np.isnan(b), np.nan, r)


def main() -> None:
    from . import tendencia
    b = tendencia.montar()
    s = b.sinais(b.romp & b.tend)
    ciks = [c for c in np.unique(b.p.empresas[b.p.emp[s.t, s.j]]) if str(c).isdigit()]
    print("empresas", len(ciks), flush=True)
    x = baixar(ciks)
    print("com balanço", x.cik.nunique(), "linhas", len(x))


if __name__ == "__main__":
    main()
