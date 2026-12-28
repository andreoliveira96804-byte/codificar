"""Simulador de carteira, um pregão por vez, com livro-caixa completo.

Ordem dos acontecimentos em cada pregão k:
  1. juros sobre o caixa do fechamento anterior; proventos com pagamento até k viram caixa;
  2. data ex: proventos por ação detida na véspera; depois o desdobramento multiplica a quantidade;
  3. abertura: vendas programadas (prazo, stop aberto em gap, evento terminal) e depois compras reservadas na véspera;
  4. durante a sessão: stops tocados (só na variante com stop) e gatilhos intradiários;
  5. fechamento: marcação a mercado e reserva de ordens para a abertura seguinte.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import floor

import numpy as np
import pandas as pd

from .painel import Painel
from .protocolo import Bloco
from .sinais import Indicadores


@dataclass(frozen=True)
class Parametros:
    custo: float = 0.001                 # por lado
    capital: float = 100_000.0
    max_posicoes: int = 10
    peso: float = 0.10
    fracao_adv: float = 0.001
    saida: int = 10
    ordem_minima: float = 1.0
    remunera_caixa: bool = True
    stop: bool = False                   # variante de swing trade
    stop_atr: float = 2.0
    minimas: int = 10
    risco: float | None = None           # orçamento de risco por operação (fração do patrimônio)
    intradiario: bool = False
    registrar_ordens: bool = True

    @classmethod
    def do_protocolo(cls, cfg: dict, **kw) -> "Parametros":
        c = cfg["carteira"]
        base = dict(custo=cfg["custos"]["principal_pb_por_lado"] / 1e4, capital=float(c["capital_inicial"]), max_posicoes=c["max_posicoes"],
                    peso=c["peso_maximo"], fracao_adv=c["fracao_volume_financeiro"], saida=c["saida_pregoes"], ordem_minima=c["ordem_minima_usd"])
        s = cfg["secundarios"]["swing"]
        if kw.get("stop") or kw.get("risco"):
            base.update(stop=True, stop_atr=s["stop_atr"], minimas=s["minimas"], saida=s["saida_maxima_pregoes"])
        return cls(**{**base, **kw})


@dataclass
class Resultado:
    diario: pd.DataFrame
    operacoes: pd.DataFrame
    ordens: pd.DataFrame
    parametros: Parametros = field(default_factory=Parametros)


class Mercado:
    """Vetores do painel já preparados para consulta rápida pelo simulador."""

    def __init__(self, p: Painel, ind: Indicadores, rf: np.ndarray):
        self.p, self.ind, self.rf = p, ind, rf
        tem = ~np.isnan(p.C)
        self.ultima = np.where(tem.any(0), p.T - 1 - np.argmax(tem[::-1], axis=0), -1)
        self.prov: dict[int, dict[int, list]] = {}
        for r in p.prov.itertuples():
            self.prov.setdefault(int(r.d), {}).setdefault(int(r.j), []).append((float(r.valor), int(r.d_pagto), r.tipo))
        # último fechamento válido até k, na base ajustada
        ca = pd.DataFrame(p.C * p.M).ffill().to_numpy()
        self.C_marca = ca / p.M
        self.La = p.L * p.M


def candidatos(sinais: pd.DataFrame) -> dict[int, list]:
    """Sinais de uma regra por pregão de confirmação, já no ranking do protocolo."""
    s = sinais.sort_values(["t", "adv20", "id"], ascending=[True, False, True])
    return {int(t): list(g[["j", "adv20", "atr_t", "R", "t_rompimento"]].itertuples(index=False, name=None)) for t, g in s.groupby("t")}


def simular(m: Mercado, cand: dict[int, list], b: Bloco, par: Parametros) -> Resultado:
    p, ind, c = m.p, m.ind, par.custo
    O, H, L, C, M, emp = p.O, p.H, p.L, p.C, p.M, p.emp
    caixa, receber = par.capital, {}
    pos: dict[int, dict] = {}
    ordens: list[dict] = []
    diario, ops, livro = [], [], []

    def vender(j: int, k: int, preco: float, motivo: str, com_custo: bool = True) -> None:
        nonlocal caixa, custos, vendas
        q = pos.pop(j)
        bruto = q["qtd"] * preco
        cv = bruto * c if com_custo else 0.0
        caixa += bruto - cv
        custos += cv
        vendas += bruto
        q.update(k_saida=k, preco_saida=preco, qtd_saida=q["qtd"], custo_venda=cv, motivo=motivo, valor_saida=bruto)
        ops.append(q)

    for k in range(b.ini, b.fim + 1):
        juros = proventos = custos = compras = vendas = 0.0
        if k > b.ini:
            juros = caixa * m.rf[k] if par.remunera_caixa else 0.0
            for d in [d for d in receber if d <= k]:
                caixa += receber.pop(d)
            hoje = m.prov.get(k, {})
            for j, q in pos.items():
                for valor, d_pg, tipo in hoje.get(j, ()):
                    bruto = q["qtd"] * valor
                    cx = bruto * c if tipo == "cisao" else 0.0           # a ação recebida é vendida na abertura
                    proventos += bruto
                    custos += cx
                    q["proventos"] += bruto
                    q["custo_cisao"] += cx
                    if d_pg <= k:
                        caixa += bruto - cx
                    else:
                        receber[d_pg] = receber.get(d_pg, 0.0) + bruto - cx
                f = M[k, j] / M[k - 1, j]
                if f != 1.0:
                    q["qtd"] *= f
            # abertura: vendas
            for j in list(pos):
                q, o = pos[j], O[k, j]
                if k > m.ultima[j]:
                    vender(j, k, m.C_marca[k, j], "evento_terminal", com_custo=False)
                    continue
                if par.stop and k > q["e"]:
                    w = m.La[max(0, k - par.minimas):k, j]
                    if len(w) == par.minimas and not np.isnan(w).any():
                        q["stop"] = max(q["stop"], w.min())
                if np.isnan(o):
                    continue
                if k >= q["e"] + par.saida:
                    vender(j, k, o, "prazo" if k == q["e"] + par.saida else "prazo_atrasado_por_suspensao")
                elif par.stop and o <= q["stop"] / M[k, j]:
                    vender(j, k, o, "stop_na_abertura")
            # abertura (ou gatilho): compras reservadas na véspera
            for od in ordens:
                j, preco = od["j"], O[k, od["j"]]
                if par.intradiario and not np.isnan(preco) and preco < od["gatilho"]:
                    preco = od["gatilho"] if H[k, j] >= od["gatilho"] - 1e-9 else -1.0
                if np.isnan(preco):
                    od["linha"]["situacao"] = "cancelada_abertura_inviavel"
                    continue
                if preco < 0:
                    od["linha"]["situacao"] = "nao_acionada"
                    continue
                if par.risco is None:
                    qtd = od["reserva"] / (1 + c) / preco
                else:
                    planejada = floor(od["qtd"] * M[k, j] / M[k - 1, j] + 1e-9)
                    qtd = min(planejada, floor(od["reserva"] / (preco * (1 + c)) + 1e-9))
                    od["linha"].update(qtd_planejada=planejada, qtd_executada=qtd)
                    if qtd <= 0:
                        od["linha"]["situacao"] = "cancelada_reserva_insuficiente"
                        continue
                bruto = qtd * preco
                cc = bruto * c
                caixa -= bruto + cc
                custos += cc
                compras += bruto
                od["linha"].update(situacao="executada", preco_execucao=preco)
                pos[j] = dict(j=j, t=od["t"], t_rompimento=od["t0"], e=k, preco_entrada=preco, qtd=qtd, qtd_entrada=qtd, valor_entrada=bruto,
                              custo_compra=cc, proventos=0.0, custo_cisao=0.0, R=od["R"], M_e=M[k, j], patrimonio_ref=od["patrimonio"], adv20=od["adv"],
                              stop=preco * M[k, j] - par.stop_atr * od["atr"] * M[od["t"], j] if par.stop else np.nan)
                pos[j]["stop_inicial"] = pos[j]["stop"] / M[k, j]
            ordens = []
            # durante a sessão: stops
            if par.stop:
                for j in list(pos):
                    s = pos[j]["stop"] / M[k, j]
                    if not np.isnan(L[k, j]) and L[k, j] <= s:
                        vender(j, k, s, "stop")
            caixa += juros
        if k == b.fim:
            for j in list(pos):
                vender(j, k, m.C_marca[k, j], "saida_administrativa_fronteira")
        acoes = sum(q["qtd"] * m.C_marca[k, j] for j, q in pos.items())
        a_receber = sum(receber.values())
        patrimonio = caixa + a_receber + acoes
        diario.append((k, patrimonio, caixa, a_receber, acoes, len(pos), juros, proventos, custos, compras, vendas))
        if k == b.fim:
            break

        # decisão no fechamento de k
        if par.intradiario:
            fila = cand.get(k + 1, ())
        else:
            fila = cand.get(k, ())
        vagas, livre = par.max_posicoes - len(pos), caixa
        empresas = {emp[k, j] for j in pos}
        for n, (j, adv, atr, R, t0) in enumerate(fila, 1):
            linha = dict(k=k, j=j, ordem_no_ranking=n, adv20=adv, situacao="", limite="", reserva=0.0)
            if j in pos:
                linha["situacao"] = "ignorada_papel_em_carteira"
            elif emp[k, j] in empresas:
                linha["situacao"] = "ignorada_empresa_em_carteira"
            elif vagas <= 0:
                if par.intradiario:
                    break
                linha["situacao"] = "recusada_sem_vaga"
            else:
                tetos = dict(patrimonio=par.peso * patrimonio, caixa=livre, liquidez=par.fracao_adv * adv)
                limite = min(tetos, key=tetos.get)
                reserva, extra = tetos[limite], {}
                if par.risco is not None:
                    unit = C[k, j] * (1 + c)
                    q_risco = floor(par.risco * patrimonio / (par.stop_atr * atr) + 1e-9)
                    q_teto = floor(reserva / unit + 1e-9)
                    qtd = min(q_risco, q_teto)
                    limite = "risco" if q_risco <= q_teto else limite
                    reserva = qtd * unit
                    extra = dict(qtd=qtd)
                    linha.update(qtd_risco=q_risco, atr=atr)
                linha.update(limite=limite, reserva=reserva)
                if reserva < par.ordem_minima:
                    linha["situacao"] = "recusada_sem_" + ("caixa" if limite == "caixa" else "liquidez" if limite == "liquidez" else "quantidade")
                else:
                    linha["situacao"] = "enviada"
                    gat = (floor(R / M[k + 1, j] * 100 + 1e-6) + 1) / 100 if par.intradiario else np.nan
                    ordens.append(dict(j=j, t=k, t0=t0, reserva=reserva, R=R, atr=atr, adv=adv, patrimonio=patrimonio, gatilho=gat, linha=linha, **extra))
                    livre -= reserva
                    vagas -= 1
                    empresas.add(emp[k, j])
            if par.registrar_ordens:
                livro.append(linha)

    d = pd.DataFrame(diario, columns=["k", "patrimonio", "caixa", "a_receber", "acoes", "n_posicoes", "juros", "proventos", "custos", "compras", "vendas"])
    d["data"] = p.datas[d.k]
    d["peso_acoes"] = d.acoes / d.patrimonio
    d["ret"] = d.patrimonio.pct_change()
    return Resultado(d, _tabela_operacoes(m, ops), pd.DataFrame(livro), par)


def _tabela_operacoes(m: Mercado, ops: list[dict]) -> pd.DataFrame:
    p = m.p
    if not ops:
        return pd.DataFrame(columns=["j", "e", "k_saida", "ret_liquido", "ret_bruto", "resultado", "motivo"])
    o = pd.DataFrame(ops).drop(columns=["qtd", "stop"])
    e, j, x, t = o.e.to_numpy(), o.j.to_numpy(), o.k_saida.to_numpy(), o.t.to_numpy()
    o["custos"] = o.custo_compra + o.custo_venda + o.custo_cisao
    o["resultado"] = o.valor_saida - o.valor_entrada + o.proventos - o.custos
    o["ret_liquido"] = o.resultado / (o.valor_entrada + o.custo_compra)
    o["ret_bruto"] = (o.valor_saida + o.proventos) / o.valor_entrada - 1
    o["pregoes"] = x - e
    o["id"], o["ticker"], o["empresa"] = p.ids[j], p.tickers[p.tk[t, j]], p.nomes[j]
    for nome, k in (("data_rompimento", o.t_rompimento), ("data_confirmacao", o.t), ("data_entrada", o.e), ("data_saida", o.k_saida)):
        o[nome] = p.datas[k.to_numpy()]
    o["resistencia"] = o.R / p.M[t, j]
    return o.sort_values(["e", "j"], ignore_index=True)
