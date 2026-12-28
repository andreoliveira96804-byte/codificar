"""A carteira do protocolo comprando só sinais que surgem depois do dia do gap, conforme a nota ECT.

Para cada regra A–F há uma conta por faixa de nota, uma com todas as notas (os mesmos gaps, sem olhar a nota) e uma com os
sinais do mercado inteiro. Como há mais sinais que vagas, parte do resultado é sorte de quais a conta pega; por isso cada
uma é refeita pulando ao acaso 1 em cada 10 sinais.
"""
from __future__ import annotations

from multiprocessing import get_context

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import ect, sinais
from .carteira import Parametros, candidatos, simular
from .ect import FAIXAS
from .ect_analise import SINAIS, csv
from .protocolo import REGRAS

MINIMO = 50
CUSTOS, SORTEIOS, PULA, TODAS, SEM = (.0025, .005), 20, .10, "todas", "mercado inteiro"
_M: dict = {}


def _rodar(regra: str, faixa: str) -> dict:
    es, s = _M["es"], _M["s"]
    s = s[(s.regra == regra) & (s.faixa == faixa)]
    conta = lambda d, **kw: simular(es.m, candidatos(d), es.bl, Parametros.do_protocolo(es.cfg, registrar_ordens=False, **kw))
    out = dict(regra=regra, faixa=faixa, sinais=len(s), principal=conta(s), custos={c: conta(s, custo=c).diario.ret.to_numpy()[1:] for c in CUSTOS}, sorteios=[])
    for i in range(SORTEIOS):
        fica = np.random.default_rng([es.pl["inferencia"]["semente"], i]).random(len(s)) >= PULA
        out["sorteios"].append(conta(s[fica]).diario.ret.to_numpy()[1:])
    return out


def carteiras() -> None:
    es = ect.montar()
    nota = pd.read_parquet(SINAIS)
    nota = nota[~nota.no_dia_do_gap]
    s = pd.concat([nota, nota.assign(faixa=TODAS), sinais.tabela(es.p, es.ind, es.cfg, es.bl)[0].assign(faixa=SEM)], ignore_index=True)
    _M.update(es=es, s=s)
    tarefas = [(r, f) for f in (SEM, TODAS, *FAIXAS) for r in REGRAS]
    with get_context("fork").Pool(4) as pool:                       # os processos herdam o painel, sem copiar
        res = {(z["regra"], z["faixa"]): z for z in pool.starmap(_rodar, tarefas, chunksize=1)}
    k = np.arange(es.bl.ini + 1, es.bl.fim + 1)
    rf, ano = es.m.rf[k], np.array([d[:4] for d in es.p.datas[k]])
    spy = av.spy_comprado(es.p.spy, es.bl.ini, es.bl.fim, Parametros.do_protocolo(es.cfg).custo)
    per = {"2023 a 2026": ano > "0", "2023–2024": ano < "2025", "2025–2026": ano >= "2025"}
    total, lin, dif, dia = lambda r: float(np.prod(1 + r) - 1), [], [], {"data": es.p.datas[k], "SPY": np.cumprod(1 + spy)}
    med = lambda r, c: {n: v for n, v in av.metricas_serie(r[c], rf[c]).items() if n in ("retorno_total", "cagr", "sharpe", "drawdown_max")}
    for (r, f), z in res.items():
        d, o = z["principal"].diario, z["principal"].operacoes
        ret = z["ret"] = d.ret.to_numpy()[1:]
        dia[f"{r} {f}"] = np.cumprod(1 + ret)
        sh, tt = np.array([av.sharpe(y - rf) for y in z["sorteios"]]), np.array([total(y) for y in z["sorteios"]])
        for nome, c in per.items():
            w = o[[(x < "2025") if nome == "2023–2024" else (x >= "2025") if nome == "2025–2026" else True for x in o.data_entrada]] if len(o) else o
            lin.append(dict(regra=r, faixa=f, periodo=nome, sinais=z["sinais"], operacoes=len(w), exposicao=float(d.peso_acoes.to_numpy()[1:][c].mean()), **med(ret, c), taxa_acerto=(w.ret_liquido > 0).mean(), expectativa=w.ret_liquido.mean(),
                            **(dict(**{n: v for n, v in av.metricas_operacoes(o).items() if n in ("lucro_liquido", "dez_maiores")}, retorno_custo_25pb=total(z["custos"][.0025]), retorno_custo_50pb=total(z["custos"][.005]), sorteio_retorno_min=tt.min(), sorteio_retorno_mediano=np.median(tt), sorteio_retorno_max=tt.max(),
                                    sorteio_sharpe_min=sh.min(), sorteio_sharpe_max=sh.max()) if nome == "2023 a 2026" else {})))
    lin += [dict(regra="SPY", faixa="", periodo=nome, exposicao=1.0, **med(spy, c)) for nome, c in per.items()]
    lin += [dict(regra="caixa", faixa="", periodo=nome, exposicao=0.0, retorno_total=total(rf[c])) for nome, c in per.items()]
    csv(pd.DataFrame(lin), "depois_carteiras")
    csv(pd.DataFrame(dia), "depois_carteiras_patrimonio")
    for r in REGRAS:
        a, b, n, m = (res[(r, f)] for f in ("alta", "baixa", TODAS, SEM))
        if min(len(z["principal"].operacoes) for z in (a, b)) < MINIMO:
            dif.append(dict(regra=r, situacao="poucas operações"))
            continue
        for nome, c in per.items():
            for contra, base, outra in (("nota baixa", b["ret"], b), ("todas as notas", n["ret"], n), (SEM, m["ret"], m), ("SPY", spy, None)):
                _, q = av.inferencia_sharpe(pd.DataFrame(dict(base=(base - rf)[c], alta=(a["ret"] - rf)[c])), es.cfg)
                dif.append(dict(regra=r, periodo=nome, contra=contra, **q.iloc[0][["dif", "ic_inf", "ic_sup", "p"]], situacao="",
                                sorteios_a_favor=sum(av.sharpe(x - rf) > av.sharpe(y - rf) for x in a["sorteios"] for y in outra["sorteios"]) / SORTEIOS ** 2 if outra and nome == "2023 a 2026" else np.nan))
    print(csv(pd.DataFrame(dif), "depois_carteiras_contrastes").round(3).to_string())


if __name__ == "__main__":
    carteiras()
