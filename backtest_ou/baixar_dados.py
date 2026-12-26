"""Baixa da API Massive (ex-Polygon.io) os dados do backtest OU + limiar.

Uso:  MASSIVE_API_KEY=suachave python baixar_dados.py [pasta_dados]

Tudo é "point-in-time" (como era conhecido na data): a lista de ações de cada mês
inclui as que depois saíram da bolsa, o que evita o viés de sobrevivência.
O script é retomável: arquivos já baixados são pulados.
"""
import datetime as dt
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

API = "https://api.massive.com"
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_5_Factors_2x3_daily_CSV.zip"
INICIO, FIM = dt.date(2021, 12, 27), dt.date(2026, 12, 24)
VOLUME_MIN_USD = 10e6   # só consulta nº de ações de quem negocia ao menos isto/dia (mediana do mês)
_local = threading.local()


def get(url, **params):
    """GET com novas tentativas; devolve o JSON ou None se a API não tem o dado (404)."""
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        if os.environ.get("MASSIVE_API_KEY"):
            _local.s.headers["Authorization"] = "Bearer " + os.environ["MASSIVE_API_KEY"]
    erro = None
    for k in range(7):
        try:
            r = _local.s.get(url if url.startswith("http") else API + url, params=params, timeout=60)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            erro = f"{r.status_code} {r.text[:150]}"
            if r.status_code in (401, 403):
                break
        except requests.RequestException as e:
            erro = repr(e)[:150]
        time.sleep(1.5 * 2 ** k)
    raise RuntimeError(f"falha em {url} {params}: {erro}")


def paginado(url, **params):
    linhas, j = [], get(url, **params)
    while j:
        linhas += j.get("results") or []
        j = get(j["next_url"]) if j.get("next_url") else None
    return linhas


def salva(arq, obj):
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj))
    tmp.replace(arq)


def main():
    raiz = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "dados")
    for sub in ("grouped", "listas", "detalhes"):
        (raiz / sub).mkdir(parents=True, exist_ok=True)

    # 1) Preços de fechamento/abertura SEM ajuste, todas as ações de cada pregão
    def dia(d):
        arq = raiz / "grouped" / f"{d}.npz"
        if arq.exists():
            return
        R = (get(f"/v2/aggs/grouped/locale/us/market/stocks/{d}", adjusted="false") or {}).get("results")
        if R:
            tmp = raiz / "grouped" / f"{d}.tmp.npz"
            np.savez(tmp, t=np.array([x["T"] for x in R]),
                     **{k: np.array([x.get(k, np.nan) for x in R], float) for k in ("o", "c", "v", "vw")})
            tmp.replace(arq)

    dias = [INICIO + dt.timedelta(i) for i in range((FIM - INICIO).days + 1)]
    with ThreadPoolExecutor(12) as ex:
        list(ex.map(dia, [d for d in dias if d.weekday() < 5]))
    pregoes = sorted(p.stem for p in (raiz / "grouped").glob("????-??-??.npz"))
    print("pregões:", len(pregoes), pregoes[0], pregoes[-1], flush=True)

    # 2) Lista de ações ordinárias (tipo CS, common stock) no último pregão de cada mês
    fim_mes = sorted({d[:7]: d for d in pregoes}.values())

    def lista(d):
        arq = raiz / "listas" / f"{d}.json"
        if not arq.exists():
            L = paginado("/v3/reference/tickers", market="stocks", type="CS", date=d, limit=1000)
            salva(arq, [{k: x.get(k) for k in ("ticker", "name", "cik", "composite_figi", "share_class_figi")} for x in L])

    def eventos(nome, campo, extras):
        arq = raiz / f"{nome}.json"
        if arq.exists():
            return
        cortes = [f"{a}-{m:02d}-01" for a in range(INICIO.year, FIM.year + 2) for m in (1, 4, 7, 10)]
        cortes = [c for c in cortes if "2021-10-01" <= c <= "2027-01-01"]
        def parte(ab):
            return paginado(f"/v3/reference/{nome}", limit=1000, **{campo + ".gte": ab[0], campo + ".lt": ab[1]})
        with ThreadPoolExecutor(8) as ex:
            partes = list(ex.map(parte, zip(cortes[:-1], cortes[1:])))
        salva(arq, [{k: x.get(k) for k in ["ticker", campo] + extras} for p in partes for x in p])

    with ThreadPoolExecutor(14) as ex:
        f = [ex.submit(eventos, "splits", "execution_date", ["split_from", "split_to"]),
             ex.submit(eventos, "dividends", "ex_dividend_date", ["cash_amount", "currency", "dividend_type"])]
        list(ex.map(lista, fim_mes))
        [x.result() for x in f]
    print("listas mensais:", len(fim_mes), flush=True)

    # 3) Nº de ações em circulação, por trimestre, só das ações líquidas
    trimestres = [d for d in fim_mes if d[5:7] in ("12", "03", "06", "09")] + [fim_mes[-1]]
    tarefas = []
    for d in sorted(set(trimestres)):
        cs = {x["ticker"] for x in json.loads((raiz / "listas" / f"{d}.json").read_text())}
        vol = {}
        for p in [p for p in pregoes if p[:7] == d[:7]]:
            z = np.load(raiz / "grouped" / f"{p}.npz")
            for t, x in zip(z["t"].tolist(), (z["c"] * z["v"]).tolist()):
                vol.setdefault(t, []).append(x)
        tarefas += [(d, t) for t in sorted(cs) if t in vol and np.median(vol[t]) >= VOLUME_MIN_USD]
    print("consultas de nº de ações:", len(tarefas), flush=True)

    def detalhe(dt_):
        d, t = dt_
        r = (get(f"/v3/reference/tickers/{t}", date=d) or {}).get("results", {})
        return d, t, {k: r.get(k) for k in ("share_class_shares_outstanding", "weighted_shares_outstanding", "market_cap")}

    with ThreadPoolExecutor(32) as ex:
        for d in sorted({x[0] for x in tarefas}):
            arq = raiz / "detalhes" / f"{d}.json"
            if not arq.exists():
                salva(arq, {t: r for _, t, r in ex.map(detalhe, [x for x in tarefas if x[0] == d])})
    # 4) Taxa livre de risco diária: biblioteca de dados de Kenneth French
    arq = raiz / "ff5.zip"
    if not arq.exists():
        r = requests.get(FRENCH, timeout=60)
        r.raise_for_status()
        arq.write_bytes(r.content)
    print("ok", flush=True)


if __name__ == "__main__":
    main()
