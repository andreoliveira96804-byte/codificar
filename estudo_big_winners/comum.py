"""Configurações e funções compartilhadas pelo estudo.

Glossário rápido
----------------
API   Application Programming Interface: a "porta" por onde um programa pede dados a outro.
SEC   Securities and Exchange Commission: a "CVM" dos Estados Unidos.
CIK   Central Index Key: o número de cadastro de cada empresa na SEC (como um CNPJ).
FIGI  Financial Instrument Global Identifier: código que identifica a ação mesmo se o ticker mudar.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent
DADOS = Path(os.environ.get("BIG_WINNERS_DADOS", RAIZ / "dados"))
RESULTADOS = Path(os.environ.get("BIG_WINNERS_RESULTADOS", RAIZ / "resultados"))

MASSIVE = "https://api.massive.com"
DOLTHUB = "https://www.dolthub.com/csv/post-no-preference/stocks/master/ohlcv"
SEC_ZIP = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{tri}.zip"


def sessao_massive() -> requests.Session:
    """Sessão HTTP para a Massive. A chave vem da variável MASSIVE_API_KEY, nunca do código."""
    s = requests.Session()
    chave = os.environ.get("MASSIVE_API_KEY")
    if chave:
        s.headers["Authorization"] = f"Bearer {chave}"
    return s


def sessao_sec() -> requests.Session:
    """A SEC exige que programas se identifiquem com nome e contato (https://www.sec.gov/developer)."""
    quem = os.environ.get("SEC_USER_AGENT")
    if not quem:
        raise SystemExit("Defina a variável SEC_USER_AGENT com seu nome e um contato, por exemplo:\n"
                         "  export SEC_USER_AGENT='Seu Nome seu@email.com'")
    s = requests.Session()
    s.headers["User-Agent"] = quem
    return s


def pedir_json(s: requests.Session, url: str, params: dict | None = None, tentativas: int = 6) -> dict:
    """GET com novas tentativas em erros temporários (limite de uso, instabilidade)."""
    ultimo = None
    for i in range(tentativas):
        try:
            r = s.get(url, params=params, timeout=60)
            if r.status_code == 200:
                return r.json()
            ultimo = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(f"{url} -> {ultimo}")
        except (requests.ConnectionError, requests.Timeout, ValueError) as e:
            ultimo = repr(e)
        time.sleep(min(2 ** i, 20))
    raise RuntimeError(f"{url} falhou após {tentativas} tentativas: {ultimo}")


def paginar(s: requests.Session, caminho: str, params: dict) -> list[dict]:
    """Percorre todas as páginas de um endpoint da Massive."""
    linhas: list[dict] = []
    url, p = MASSIVE + caminho, dict(params)
    while url:
        d = pedir_json(s, url, p)
        linhas += d.get("results") or []
        url, p = d.get("next_url"), None
    return linhas
