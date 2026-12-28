"""Carrega painel, indicadores, sinais e séries de referência uma única vez por processo."""
from __future__ import annotations

import pickle
from dataclasses import dataclass
from functools import cached_property

import numpy as np
import pandas as pd

from . import avaliacao, protocolo, sinais, terminais
from .caminhos import DADOS, RESULTADOS
from .carteira import Mercado, Parametros, Resultado, candidatos, simular
from .painel import Painel, carregar
from .protocolo import REGRAS, Bloco

CACHE = DADOS / "cache"


@dataclass
class Contexto:
    cfg: dict
    p: Painel
    ind: sinais.Indicadores
    m: Mercado
    rf: np.ndarray
    blocos: dict[str, Bloco]
    sinais: dict[str, pd.DataFrame]
    retestes: dict[str, pd.DataFrame]
    otc: pd.DataFrame

    @cached_property
    def cand(self) -> dict[tuple[str, str], dict]:
        return {(b, r): candidatos(s[s.regra == r]) for b, s in self.sinais.items() for r in REGRAS}

    @cached_property
    def fatores(self) -> pd.DataFrame:
        return avaliacao.fatores(self.p.datas)

    def simular(self, b: str, r: str, **kw) -> Resultado:
        kw.setdefault("registrar_ordens", False)
        return simular(self.m, self.cand[(b, r)], self.blocos[b], Parametros.do_protocolo(self.cfg, **kw))

    def excesso(self, res: Resultado) -> np.ndarray:
        return res.diario.ret.to_numpy()[1:] - self.rf[res.diario.k.to_numpy()[1:]]


def montar() -> Contexto:
    cfg = protocolo.ler()
    p = carregar()
    otc = terminais.aplicar(p)
    ind = sinais.calcular(p, cfg)
    rf, _ = avaliacao.serie_rf(p.datas)
    bl = {b.nome: b for b in protocolo.blocos(p.datas, cfg)}
    s, r = {}, {}
    for n, b in bl.items():
        s[n], r[n] = sinais.tabela(p, ind, cfg, b)
    return Contexto(cfg, p, ind, Mercado(p, ind, rf), rf, bl, s, r, otc)


def salvar(nome: str, obj) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"{nome}.pkl").write_bytes(pickle.dumps(obj))


def ler(nome: str):
    return pickle.loads((CACHE / f"{nome}.pkl").read_bytes())


def csv(d: pd.DataFrame, caminho: str, casas: int = 8) -> None:
    f = RESULTADOS / caminho
    f.parent.mkdir(parents=True, exist_ok=True)
    d.round({c: casas for c in d.select_dtypes("float")}).to_csv(f, index=False)
