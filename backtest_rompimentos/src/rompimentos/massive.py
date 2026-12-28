"""Cliente mínimo da API REST da Massive (antiga Polygon), com cache e repetição.

Credencial: use a variável de ambiente ``MASSIVE_API_KEY`` (ou ``POLYGON_API_KEY``).
Se nenhuma existir, a requisição segue sem cabeçalho de autorização, o que atende
ambientes em que um proxy injeta a credencial. A chave nunca é impressa nem gravada.
"""
from __future__ import annotations

import os
import random
import threading
import time
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlsplit

import orjson
import requests
from requests.adapters import HTTPAdapter

BASE = os.environ.get("MASSIVE_BASE_URL", "https://api.massive.com")
_local = threading.local()


class NaoAutorizado(RuntimeError):
    """O plano contratado não cobre o dado pedido (HTTP 403)."""


def _sessao() -> requests.Session:
    if not hasattr(_local, "s"):
        s = requests.Session()
        s.mount("https://", HTTPAdapter(pool_connections=4, pool_maxsize=4))
        s.headers["Accept-Encoding"] = "gzip"
        chave = os.environ.get("MASSIVE_API_KEY") or os.environ.get("POLYGON_API_KEY")
        if chave:
            s.headers["Authorization"] = f"Bearer {chave}"
        _local.s = s
    return _local.s


def obter(caminho: str, params: dict[str, Any] | None = None, tentativas: int = 8,
          timeout: float = 90.0) -> dict:
    """GET com repetição exponencial em 429/5xx/queda de conexão. 404 devolve {}."""
    url = caminho if caminho.startswith("http") else BASE + caminho
    erro: Exception | None = None
    for i in range(tentativas):
        try:
            r = _sessao().get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return orjson.loads(r.content)
            if r.status_code == 404:
                return {}
            if r.status_code in (401, 403) and b"NOT_AUTHORIZED" in r.content:
                raise NaoAutorizado(f"{urlsplit(url).path}: fora da cobertura do plano")
            erro = RuntimeError(f"HTTP {r.status_code} em {urlsplit(url).path}")
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError, orjson.JSONDecodeError) as e:
            erro = RuntimeError(f"{type(e).__name__} em {urlsplit(url).path}")
            _local.__dict__.pop("s", None)
        time.sleep(min(30.0, 0.5 * 2 ** i) * (0.5 + random.random()))
    raise erro  # type: ignore[misc]


def paginar(caminho: str, params: dict[str, Any]) -> Iterator[dict]:
    """Percorre todas as páginas seguindo ``next_url``."""
    d = obter(caminho, params)
    while True:
        yield from d.get("results") or []
        prox = d.get("next_url")
        if not prox:
            return
        partes = urlsplit(prox)
        d = obter(partes.path, dict(parse_qsl(partes.query)))
