"""Conta com dinheiro limitado para operações que já trazem hora de compra e hora de venda.

Segue as regras da carteira do protocolo (vagas, peso, liquidez, juros, proventos, custos), mas aceita compra e venda no meio
do pregão. Ordem dos acontecimentos em cada pregão: juros e proventos; vendas e compras da abertura; em cada barra de 5
minutos, primeiro as decisões dos candles que acabaram de fechar, depois as vendas, depois as compras; stops e vendas no
fechamento; marcação; decisões para a abertura seguinte. Quem sai no mesmo instante ainda ocupa vaga na hora da decisão.
"""
from __future__ import annotations

from collections import defaultdict
from multiprocessing import get_context

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import ect_operar
from .carteira import Mercado, Parametros, Resultado
from .ect_analise import csv
from .ect_entradas import NB, PRAZOS_MIN
from .ect_operar import ANTES, LOGO, MESMO_DIA, PEDIDA, PRINCIPAL, RECENTE, SAIDAS, TERMINAL, TODO, Mesa
from .protocolo import Bloco

SORTEIOS, PULA = 20, .10
_M: dict = {}


def conta(m: Mercado, o: pd.DataFrame, b: Bloco, par: Parametros) -> Resultado:
    """``o``: uma linha por sinal, com j, t, k, e, ke, pe, x, kx, px, motivo e adv20. x além do bloco = ainda aberta no fim."""
    p, c = m.p, par.custo
    M, emp = p.M, p.emp
    o = o[(o.t >= b.ini) & (o.e <= b.fim)]
    o = o.assign(id=p.ids[o.j]).sort_values(["t", "k", "adv20", "id"], ascending=[True, True, False, True], kind="stable")
    ops = o[["j", "t", "e", "ke", "pe", "x", "kx", "px", "motivo", "adv20"]].to_dict("records")
    no_fecho, na_barra = defaultdict(list), defaultdict(lambda: defaultdict(list))
    for q in ops:                                                   # compra no pregão seguinte: decide no fechamento; no mesmo pregão: logo antes da barra
        if q["ke"] == 0:
            no_fecho[q["t"]].append(q)
        else:
            na_barra[q["e"]][q["ke"]].append(q)
    caixa, patrimonio, receber = par.capital, par.capital, {}
    pos: dict[int, dict] = {}
    empresas: dict[int, int] = {}
    ordens: list[tuple[dict, float]] = []
    diario, feitas = [], []

    def vender(j: int, k: int, preco: float, motivo: int, cobra: bool) -> None:
        nonlocal caixa, custos, vendas
        q = pos.pop(j)
        empresas.pop(q["emp"])
        bruto = q["qtd"] * preco
        cv = bruto * c if cobra else 0.0
        caixa += bruto - cv
        custos += cv
        vendas += bruto
        feitas.append(dict(j=j, t=q["t"], e=q["e"], ke=q["ke"], k_saida=k, preco_entrada=q["pe"], preco_saida=preco, qtd_entrada=q["qtd0"], valor_entrada=q["valor"], valor_saida=bruto,
                           proventos=q["proventos"], custos=q["custos"] + cv, motivo=motivo, adv20=q["adv20"]))

    def comprar(k: int, q: dict, reserva: float) -> None:
        nonlocal caixa, custos, compras
        if np.isnan(q["pe"]):
            return
        qtd = reserva / (1 + c) / q["pe"]
        bruto = qtd * q["pe"]
        caixa -= bruto * (1 + c)
        custos += bruto * c
        compras += bruto
        pos[q["j"]] = dict(q, qtd=qtd, qtd0=qtd, valor=bruto, custos=bruto * c, proventos=0.0, emp=int(emp[q["t"], q["j"]]))
        empresas[int(emp[q["t"], q["j"]])] = q["j"]

    def decidir(k: int, fila: list[dict]) -> list[tuple[dict, float]]:
        vagas, livre, novas, pedidas = par.max_posicoes - len(pos), caixa, [], set()
        for q in fila:
            j, em = q["j"], int(emp[q["t"], q["j"]])
            if vagas <= 0:
                break
            if j in pos or em in empresas or em in pedidas:
                continue
            reserva = min(par.peso * patrimonio, livre, par.fracao_adv * q["adv20"])
            if not reserva >= par.ordem_minima:
                continue
            novas.append((q, reserva))
            pedidas.add(em)
            livre -= reserva
            vagas -= 1
        return novas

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
                    cx = bruto * c if tipo == "cisao" else 0.0
                    proventos += bruto
                    custos += cx
                    q["proventos"] += bruto
                    q["custos"] += cx
                    if d_pg <= k:
                        caixa += bruto - cx
                    else:
                        receber[d_pg] = receber.get(d_pg, 0.0) + bruto - cx
                f = M[k, j] / M[k - 1, j]
                if f != 1.0:
                    q["qtd"] *= f
            saem = defaultdict(list)
            for j, q in pos.items():
                if q["x"] == k:
                    saem[q["kx"]].append(j)
            for j in saem.pop(0, ()):
                vender(j, k, pos[j]["px"], pos[j]["motivo"], pos[j]["motivo"] != TERMINAL)
            for q, reserva in ordens:
                comprar(k, q, reserva)
                if q["x"] == k and q["j"] in pos:                   # stop no próprio dia da compra
                    saem[q["kx"]].append(q["j"])
            barras = na_barra.get(k, {})
            for h in range(1, NB):
                novas = decidir(k, barras[h]) if h in barras else ()
                for j in saem.pop(h, ()):
                    vender(j, k, pos[j]["px"], pos[j]["motivo"], pos[j]["motivo"] != TERMINAL)
                for q, reserva in novas:
                    comprar(k, q, reserva)
                    if q["x"] == k and q["j"] in pos:
                        saem[q["kx"]].append(q["j"])
            for h in sorted(saem):
                for j in saem[h]:
                    vender(j, k, pos[j]["px"], pos[j]["motivo"], pos[j]["motivo"] != TERMINAL)
            caixa += juros
        if k == b.fim:
            for j in list(pos):
                vender(j, k, m.C_marca[k, j], -1, True)
        acoes = sum(q["qtd"] * m.C_marca[k, j] for j, q in pos.items())
        a_receber = sum(receber.values())
        patrimonio = caixa + a_receber + acoes
        diario.append((k, patrimonio, caixa, a_receber, acoes, len(pos), juros, proventos, custos, compras, vendas))
        ordens = decidir(k, no_fecho.get(k, [])) if k < b.fim else []
    d = pd.DataFrame(diario, columns=["k", "patrimonio", "caixa", "a_receber", "acoes", "n_posicoes", "juros", "proventos", "custos", "compras", "vendas"])
    d["data"] = p.datas[d.k]
    d["peso_acoes"] = d.acoes / d.patrimonio
    d["ret"] = d.patrimonio.pct_change()
    f = pd.DataFrame(feitas, columns=["j", "t", "e", "ke", "k_saida", "preco_entrada", "preco_saida", "qtd_entrada", "valor_entrada", "valor_saida", "proventos", "custos", "motivo", "adv20"])
    f["resultado"] = f.valor_saida - f.valor_entrada + f.proventos - f.custos
    f["ret_liquido"] = f.resultado / (f.valor_entrada * (1 + c))
    return Resultado(d, f, pd.DataFrame(), par)


# ------------------------------------------------------------------ as contas do plano
def contas_do_plano() -> list[tuple[str, str]]:
    k = [f"keltner {m} min + filtros" for m in PRAZOS_MIN]
    return [(PEDIDA, x) for x in SAIDAS] + [("keltner diário + filtros", PRINCIPAL)] + [(r, PRINCIPAL) for r in k] + [(r, MESMO_DIA) for r in k] + [(LOGO, PRINCIPAL)]


POSTERIOR = ("até 20 pregões", "20 pregões")                         # conta fora do plano, acrescentada depois da primeira rodada: só ilustra


def ordens_da_conta(mesa: Mesa, s: pd.DataFrame, saida: str, nota: float) -> pd.DataFrame:
    """Todos os sinais de nota alta em ações que passam nos filtros de preço e liquidez, com a venda já definida."""
    es = mesa.es
    s = s[(es.ev.nota.to_numpy()[s.i] >= nota) & es.ind.elegivel[s.t, s.j]]
    if saida == MESMO_DIA:
        s = s[(s.ke > 0) & (s.e == s.t)].drop_duplicates(["i", "t"])
    o = mesa.operar(s, saida, abertas=True)
    return o.assign(adv20=es.ind.ADV[o.t, o.j])


def _rodar(chave: tuple[str, str]) -> dict:
    es, o, custos = _M["es"], _M["ordens"][chave], _M["custos"]
    par = lambda c: Parametros.do_protocolo(es.cfg, registrar_ordens=False, custo=c / 1e4)
    r = {c: conta(es.m, o, es.bl, par(c)) for c in custos}
    par_dia, sorte = pd.factorize(o.i.astype(np.int64) * 10_000 + o.t)[0], []
    for n in range(SORTEIOS):
        fica = np.random.default_rng([es.pl["inferencia"]["semente"], n]).random(par_dia.max(initial=0) + 1) >= PULA
        sorte.append(conta(es.m, o[fica[par_dia]], es.bl, par(custos[0])).diario.ret.to_numpy()[1:])
    return dict(chave=chave, sinais=len(o), r=r, sorte=sorte)


def contas(mesa: Mesa, ent: dict[str, pd.DataFrame]) -> None:
    es, pl = mesa.es, mesa.pl
    lista, custos = [*contas_do_plano(), POSTERIOR], pl["carteira"]["custos_pb_por_lado"]
    fonte = {**ent, LOGO: ect_operar.logo(es)}
    _M.update(es=es, custos=custos, ordens={k: ordens_da_conta(mesa, fonte[k[0]], k[1], pl["eventos"]["nota_minima"]) for k in lista})
    with get_context("fork").Pool(4) as pool:
        res = pool.map(_rodar, lista, chunksize=1)
    k = np.arange(es.bl.ini + 1, es.bl.fim + 1)
    rf, ano = es.m.rf[k], np.array([d[:4] for d in es.p.datas[k]])
    spy = av.spy_comprado(es.p.spy, es.bl.ini, es.bl.fim, custos[0] / 1e4)
    per = {TODO: ano > "0", ANTES: ano < "2025", RECENTE: ano >= "2025"}
    total = lambda r: float(np.prod(1 + r) - 1)
    med = lambda r, c: {n: v for n, v in av.metricas_serie(r[c], rf[c]).items() if n in ("retorno_total", "cagr", "vol_anual", "sharpe", "drawdown_max")}
    lin, dia, ops, anos = [], {"data": es.p.datas[k], "SPY": np.cumprod(1 + spy)}, [], []
    for z in res:
        (r, x), d, o = z["chave"], z["r"][custos[0]].diario, z["r"][custos[0]].operacoes
        ret, nome = d.ret.to_numpy()[1:], f"{r} · {x}"
        dia[nome] = np.cumprod(1 + ret)
        sh, tt = np.array([av.sharpe(y - rf) for y in z["sorte"]]), np.array([total(y) for y in z["sorte"]])
        giro = (d.compras / d.patrimonio).to_numpy()[1:]
        for p, c in per.items():
            _, q = av.inferencia_sharpe(pd.DataFrame(dict(spy=(spy - rf)[c], conta=(ret - rf)[c])), es.cfg)
            w = o[c[np.clip(o.e - es.bl.ini - 1, 0, len(c) - 1)]]
            lin.append(dict(entrada=r, saida=x, periodo=p, sinais=z["sinais"], operacoes=len(w), exposicao=float((d.peso_acoes.to_numpy()[1:] if x != MESMO_DIA else giro)[c].mean()), **med(ret, c),
                            taxa_acerto=(w.ret_liquido > 0).mean(), por_operacao=w.ret_liquido.mean(), dif_sharpe_spy=q.dif[0], dif_ic_inf=q.ic_inf[0], dif_ic_sup=q.ic_sup[0], dif_p=q.p[0],
                            **(dict(patrimonio_final=d.patrimonio.iloc[-1], custos_usd=d.custos.sum(), **{f"retorno_custo_{b}pb": total(z["r"][b].diario.ret.to_numpy()[1:]) for b in custos[1:]}, sorte_retorno_min=tt.min(),
                                    sorte_retorno_mediano=np.median(tt), sorte_retorno_max=tt.max(), sorte_sharpe_min=sh.min(), sorte_sharpe_max=sh.max(), **{a: b for a, b in av.metricas_operacoes(o).items() if a in ("lucro_liquido", "dez_maiores")}) if p == TODO else {})))
        anos += [dict(entrada=r, saida=x, ano=a, retorno=total(ret[ano == a])) for a in np.unique(ano)]
        ops.append(o.assign(entrada=r, saida=x))
    lin += [dict(entrada="SPY", saida="", periodo=p, exposicao=1.0, **med(spy, c), patrimonio_final=1e5 * (1 + total(spy)) if p == TODO else np.nan) for p, c in per.items()]
    lin += [dict(entrada="caixa", saida="", periodo=p, exposicao=0.0, retorno_total=total(rf[c])) for p, c in per.items()]
    anos += [dict(entrada="SPY", saida="", ano=a, retorno=total(spy[ano == a])) for a in np.unique(ano)]
    d = csv(pd.DataFrame(lin), "operar_contas")
    csv(pd.DataFrame(dia), "operar_contas_patrimonio")
    csv(pd.DataFrame(anos), "operar_contas_anos")
    pd.concat(ops, ignore_index=True).to_parquet(ect_operar.ect.PASTA / "operar_contas_operacoes.parquet")
    c = ["entrada", "saida", "operacoes", "exposicao", "retorno_total", "cagr", "sharpe", "drawdown_max", "retorno_custo_25pb", "retorno_custo_50pb", "sorte_retorno_min", "sorte_retorno_max", "dif_sharpe_spy", "dif_p"]
    print(d[d.periodo == TODO][c].round(3).to_string())


if __name__ == "__main__":
    _mesa, _, _ent, _ = ect_operar.preparar()
    contas(_mesa, _ent)
