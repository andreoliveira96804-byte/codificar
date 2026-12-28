"""Compra e venda dos rompimentos depois do gap em ações de nota alta. Plano congelado em ``config/estudo_ect_operar.yaml``.

Cada operação tem hora de compra e hora de venda. O resultado é líquido de custo, com proventos, e é comparado com o SPY
comprado e vendido nas mesmas horas. Hora dentro do pregão: 0 = abertura, 1 a 77 = abertura daquela barra de 5 minutos.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numba import njit, prange

from . import ect, ect_barras, ect_entradas, eventos
from .ect import Estudo
from .ect_entradas import NB, PRAZOS_MIN, REGRAS_DIARIAS

OPERACOES, SINAIS_HORA, DIAS = (ect.PASTA / f"operar_{n}.parquet" for n in ("operacoes", "sinais", "dias"))
FECHO, STOP_HORA = NB, NB + 1                                       # venda no fechamento; stop tocado em hora desconhecida do pregão
PRAZO, LINHA, STOP, STOP_ABERTURA, DIA, FIM_BARRAS, ATRASO, TERMINAL = range(8)
MOTIVOS = ("prazo", "fechou abaixo da linha", "stop tocado", "abriu abaixo do stop", "fim do dia", "fim dos candles baixados", "suspensão", "deixou de negociar")
PRINCIPAL, SAIDAS = "10 pregões", ("10 pregões", "20 pregões", "linha do meio", "stop de 2 ATR", "trilha de 3 ATR")
MESMO_DIA = "mesmo dia"
PEDIDA, LOGO = "regra pedida", "comprar logo"
VARIANTES = ("volume 1,5x", "volume pela mediana", "fechamento forte", "sem esticar", "até 20 pregões", "segurou o gap", "topo do gap", "sem esperar o fechamento")
VERSOES = {"": "sem filtros", " + filtros": "volume e tendência", " + filtros por hora": "volume por hora e tendência"}
TODO, ANTES, RECENTE = "2023 a 2026", "2023–2024", "2025–2026"


# ------------------------------------------------------------------ vendas
@njit(cache=True, parallel=True)
def _sair(tipo, h, mult, e, j, pe, minima, O, L, C, Cm, M, base, atr, ultima, abertas):
    """tipo: 0 prazo, 1 linha do meio, 2 stop, 3 trilha. x = -1: compra impossível ou prazo máximo fora dos dados.

    Com ``abertas``, o prazo pode passar do fim dos dados e quem não saiu antes fica com x = T (é assim que a conta usa).
    """
    n, T = len(e), len(O)
    x, kx, px, mot = np.full(n, -1), np.zeros(n, np.int64), np.full(n, np.nan), np.zeros(n, np.int64)
    for q in prange(n):
        a, b = e[q], j[q]
        if np.isnan(pe[q]) or (a + h > T - 1 and not abertas):
            continue
        m0, alvo, motivo = M[a, b], a + h, PRAZO
        s = pe[q] * m0 - mult * atr[a - 1, b]
        if tipo == 2:
            if minima[q] * m0 <= s:
                x[q], kx[q], px[q], mot[q] = a, STOP_HORA, s / m0, STOP
                continue
            for z in range(a + 1, min(a + h, T)):
                if np.isnan(O[z, b]):
                    continue
                if O[z, b] * M[z, b] <= s:
                    x[q], px[q], mot[q] = z, O[z, b], STOP_ABERTURA
                    break
                if L[z, b] * M[z, b] <= s:
                    x[q], kx[q], px[q], mot[q] = z, STOP_HORA, s / M[z, b], STOP
                    break
            if x[q] >= 0:
                continue
        elif tipo != 0:
            for z in range(a, min(a + h - 1, T)):
                c = C[z, b] * M[z, b]
                if np.isnan(c):
                    continue
                if c < (base[z, b] if tipo == 1 else s):
                    alvo, motivo = z + 1, LINHA
                    break
                if not np.isnan(atr[z, b]):
                    s = max(s, c - mult * atr[z, b])
        if alvo >= T:
            x[q], px[q] = T, Cm[T - 1, b]
            continue
        k = alvo
        while k < T and np.isnan(O[k, b]) and k <= ultima[b]:
            k += 1
        if k > ultima[b]:                                           # deixou de negociar: último fechamento, sem custo de venda
            k = max(min(ultima[b] + 1, T - 1), a)
            x[q], kx[q], px[q], mot[q] = k, FECHO, Cm[k, b], TERMINAL
        elif k >= T:
            x[q], kx[q], px[q], mot[q] = T - 1, FECHO, Cm[T - 1, b], ATRASO
        else:
            x[q], px[q], mot[q] = k, O[k, b], motivo if k == alvo else ATRASO
    return x, kx, px, mot


class Mesa:
    """Recebe sinais com hora de compra e devolve operações completas."""

    def __init__(self, es: Estudo, pl: dict, kd: dict[str, np.ndarray]):
        self.es, self.pl, self.kd = es, pl, kd
        self.c = pl["resultado"]["custo_pb_por_lado"] / 1e4
        self.D, self.spyD = eventos.proventos_acumulados(es.m, self.c), np.cumsum(es.p.spy.D.to_numpy())
        b = pd.read_parquet(ect_barras.PASTA / "SPY.parquet")
        self.spy = np.full((es.p.T, NB + 2), np.nan)
        self.spy[b.d, b.k] = b.o
        O, C = es.p.spy.O.to_numpy(), es.p.spy.C.to_numpy()
        self.spy[:, 0], self.spy[:, FECHO], self.spy[:, STOP_HORA] = O, C, (O + C) / 2
        s = pl["saidas"]
        self.regra = {"10 pregões": (0, s["principal"], 0.0), "20 pregões": (0, s["prazo_longo"], 0.0), "linha do meio": (1, s["linha_do_meio"]["maximo"], 0.0),
                      "stop de 2 ATR": (2, s["stop"]["maximo"], s["stop"]["atr"]), "trilha de 3 ATR": (3, s["trilha"]["maximo"], s["trilha"]["atr"])}

    def operar(self, s: pd.DataFrame, saida: str, abertas: bool = False) -> pd.DataFrame:
        """``abertas``: mantém as compras que ainda não tinham saído no fim dos dados, sem calcular o resultado de nenhuma."""
        p, m = self.es.p, self.es.m
        e, j, ke, pe = s.e.to_numpy(), s.j.to_numpy(), s.ke.to_numpy(), s.pe.to_numpy(float)
        if saida == MESMO_DIA:
            ok = (ke > 0) & (e == s.t.to_numpy()) & ~np.isnan(pe)
            x, kx, px, mot = np.where(ok, e, -1), np.full(len(s), FECHO), p.C[e, j], np.full(len(s), DIA)
        elif saida == "linha do meio" and "x_meio" in s:
            h = self.regra[saida][1]
            x, kx, px, mot = s.x_meio.to_numpy().copy(), s.kx_meio.to_numpy().copy(), s.px_meio.to_numpy().copy(), np.full(len(s), LINHA)
            for k, dia, motivo in ((x < 0, s.fim_barras.to_numpy() + 1, FIM_BARRAS), (np.where(x < 0, s.fim_barras.to_numpy() + 1, x) >= e + h, e + h, PRAZO)):
                alvo = np.minimum(dia, p.T - 1)
                x, kx, px, mot = np.where(k, alvo, x), np.where(k, 0, kx), np.where(k, p.O[alvo, j], px), np.where(k, motivo, mot)
            x = np.where((e + h > p.T - 1) | np.isnan(px), -1, x)
        else:
            tipo, h, mult = self.regra[saida]
            x, kx, px, mot = _sair(tipo, h, mult, e, j, pe, s.minima_e.to_numpy(float), p.O, p.L, p.C, m.C_marca, p.M, self.kd["base"], self.kd["atr"], m.ultima, abertas)
        o = s.assign(x=x, kx=kx, px=px, motivo=mot)[x >= 0].reset_index(drop=True)
        return o if abertas else self.medir(o)

    def medir(self, o: pd.DataFrame) -> pd.DataFrame:
        M = self.es.p.M
        e, x, j, ke, kx = (o[c].to_numpy() for c in ("e", "x", "j", "ke", "kx"))
        o["cresc"] = o.px.to_numpy() * M[x, j] / (o.pe.to_numpy() * M[e, j])
        o["prov"] = (self.D[x, j] - self.D[e, j]) / M[e, j] / o.pe.to_numpy()
        o["spy"] = (self.spy[x, kx] + self.spyD[x] - self.spyD[e]) / self.spy[e, ke] - 1
        o["ret"] = liquido(o, self.c)
        o["exc"] = o.ret - o.spy
        o["pregoes"] = x - e + np.where(kx == STOP_HORA, .5, kx / NB) - ke / NB
        return o


def liquido(o: pd.DataFrame, c: float) -> np.ndarray:
    """Retorno da operação com custo c por lado. Quem deixou de negociar não paga a venda."""
    return ((1 - np.where(o.motivo == TERMINAL, 0, c)) * o.cresc + o.prov).to_numpy() / (1 + c) - 1


# ------------------------------------------------------------------ entradas
def diaria(es: Estudo, d: pd.DataFrame) -> pd.DataFrame:
    """Sinal no fechamento do pregão t, compra na abertura de t+1."""
    p = es.p
    s = d[d.t + 1 < p.T]
    e, j = s.t.to_numpy() + 1, s.j.to_numpy()
    return s[["i", "j", "t"]].assign(k=NB, e=e, ke=0, pe=p.O[e, j], minima_e=p.L[e, j])


def entradas(es: Estudo, d: pd.DataFrame, s: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Todos os sinais da janela por regra, em ordem de tempo dentro de cada evento."""
    out = {r: diaria(es, d[d[r]]) for r in REGRAS_DIARIAS}
    out["sem esperar o fechamento"] = s[s.tipo == "antecipada"]
    for m in PRAZOS_MIN:
        z = s[(s.tipo == "keltner") & (s["min"] == m)]
        for v, k in zip(VERSOES, (slice(None), z.filtros, z.filtros_hora)):
            out[f"keltner {m} min{v}"] = z[k]
    return out


def logo(es: Estudo) -> pd.DataFrame:
    """Referência: comprar toda ação com gap na primeira abertura em que a nota podia ser usada, sem esperar sinal nenhum."""
    x, p = es.ev, es.p
    x = x[x.e1 < p.T]
    e, j = x.e1.to_numpy(), x.j.to_numpy()
    return pd.DataFrame(dict(i=x.index, j=j, t=e - 1, k=NB, e=e, ke=0, pe=p.O[e, j], minima_e=p.L[e, j]))


def grade(mesa: Mesa, ent: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Uma operação por evento e combinação (o primeiro sinal); na venda no mesmo dia, uma por evento e dia."""
    partes = []
    for nome, s in ent.items():
        q = s.drop_duplicates("i")
        partes += [mesa.operar(q, x).assign(entrada=nome, saida=x) for x in SAIDAS]
        if nome.startswith("keltner") and "diário" not in nome:
            q = s[(s.ke > 0) & (s.e == s.t)].drop_duplicates(["i", "t"])
            partes.append(mesa.operar(q, MESMO_DIA).assign(entrada=nome, saida=MESMO_DIA))
    q = logo(mesa.es)
    partes += [mesa.operar(q, x).assign(entrada=LOGO, saida=x) for x in SAIDAS]
    o = pd.concat(partes, ignore_index=True)
    col = ["entrada", "saida", "i", "j", "t", "k", "e", "ke", "pe", "x", "kx", "px", "motivo", "cresc", "prov", "spy", "ret", "exc", "pregoes"]
    o = o[col].astype(dict(i=np.int32, j=np.int32, t=np.int16, k=np.int16, e=np.int16, ke=np.int16, x=np.int16, kx=np.int16, motivo=np.int8, entrada="category", saida="category"))
    o["nota"], o["data"] = mesa.es.ev.nota.to_numpy()[o.i], mesa.es.p.datas[o.t]
    return o


def preparar(es: Estudo | None = None) -> tuple[Mesa, pd.DataFrame, dict[str, pd.DataFrame], pd.DataFrame]:
    es, pl = es or ect.montar(), ect.plano("estudo_ect_operar")
    d, kd = ect_entradas.dias(es, pl)
    s = ect_entradas.intradiarias(es, pl, d)
    mesa, ent = Mesa(es, pl, kd), entradas(es, d, s)
    return mesa, d, ent, s
