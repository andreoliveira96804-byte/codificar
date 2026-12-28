"""Registro de qualidade dos dados: cobertura, sessão regular, abertura e ajustes aplicados."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .caminhos import BRUTOS, PAINEL
from .calendario import tabela
from .contexto import csv, montar


def _abertura_30min(p, celulas: np.ndarray) -> tuple[int, int]:
    """Em quantos dias-papel elegíveis a abertura diária coincide com a primeira barra regular de 30 minutos?"""
    di = {d: k for k, d in enumerate(p.datas)}
    k, j = np.nonzero(celulas)
    t = p.tk[k, j]
    o = np.argsort(t, kind="stable")
    k, j, t = k[o], j[o], t[o]
    iguais = total = 0
    u, a = np.unique(t, return_index=True)
    for cod, x, y in zip(u, a, np.r_[a[1:], len(t)]):
        q = pq.read_table(BRUTOS / "intradiario" / f"{p.tickers[cod]}.parquet", columns=["data", "o30"]).to_pydict()
        v = np.full(p.T, np.nan)
        idx = [(di[d], z) for d, z in zip(q["data"], q["o30"]) if d in di and z is not None]
        v[[i for i, _ in idx]] = [z for _, z in idx]
        r = v[k[x:y]] / p.O[k[x:y], j[x:y]] - 1
        ok = ~np.isnan(r)
        total += int(ok.sum())
        iguais += int((np.abs(r[ok]) < 1e-4).sum())
    return iguais, total


def main() -> None:
    cx = montar()
    p, el = cx.p, cx.ind.elegivel
    reg = pd.read_csv(PAINEL / "log_painel.csv", keep_default_na=False)
    csv(reg[["evento", "ticker", "data", "detalhe"]], "qualidade/registro_de_qualidade.csv")
    cal = tabela()
    cal = cal[(cal.data >= p.datas[0]) & (cal.data <= p.datas[-1])].data.to_numpy()
    fora = (1 - p.V / p.V_dia)[el]
    fora = fora[~np.isnan(fora)]
    ig, tot = _abertura_30min(p, el)
    ini = min(b.ini for b in cx.blocos.values())
    linhas = [
        ("primeiro pregão com dados", p.datas[0], "limite do plano: 5 anos corridos"),
        ("último pregão com dados", p.datas[-1], "último pregão completo disponível"),
        ("pregões no painel", p.T, ""),
        ("pregões iguais ao calendário da NYSE", bool(len(cal) == p.T and (cal == p.datas).all()), "exchange_calendars"),
        ("papéis no painel", p.N, "com ao menos um dia potencialmente elegível"),
        ("papéis elegíveis em algum dia avaliado", int(el[ini:].any(0).sum()), ""),
        ("papéis que deixaram de negociar antes do fim", int((cx.m.ultima < p.T - 1).sum()), "falidos, adquiridos ou deslistados: permanecem até o último dia"),
        ("dias-papel elegíveis com volume estendido conhecido", len(fora), ""),
        ("volume fora da sessão regular: média", round(float(fora.mean()), 4), "parcela do volume diário, retirada dos cálculos"),
        ("volume fora da sessão regular: mediana", round(float(np.median(fora)), 4), ""),
        ("volume fora da sessão regular: percentil 95", round(float(np.quantile(fora, .95)), 4), ""),
        ("abertura diária igual à 1ª barra regular de 30 min", round(ig / tot, 6), f"{tot} dias-papel elegíveis"),
        ("desdobramentos e grupamentos aplicados", reg[reg.evento == "splits_aplicados"].detalhe.iloc[0], ""),
        ("cisões creditadas", int((reg.evento == "cisao_creditada").sum()), "valor da empresa filha na data ex"),
        ("emissores estrangeiros fora do universo", reg[reg.evento == "emissores_estrangeiros_fora_do_universo"].detalhe.iloc[0], "relatórios 20-F/40-F/6-K"),
        ("trocas de ticker ligadas ao mesmo papel", int((reg.evento == "mudanca_de_ticker").sum()), ""),
        ("tickers reutilizados separados", int((reg.evento == "ticker_reutilizado").sum()), ""),
    ]
    csv(pd.DataFrame(linhas, columns=["item", "valor", "observacao"]), "qualidade/resumo.csv")
    d = pd.DataFrame(dict(mes=[x[:7] for x in p.datas], listadas=(p.listado & p.eua).sum(1), elegiveis=el.sum(1), sinais_A=cx.ind.A.sum(1), acima=(cx.ind.A.sum(1) / np.maximum(el.sum(1), 1))))
    m = d.groupby("mes").agg(pregoes=("listadas", "size"), acoes_domesticas_listadas=("listadas", "mean"), elegiveis=("elegiveis", "mean"), sinais_A_por_dia=("sinais_A", "mean"),
                             parcela_elegiveis_com_sinal=("acima", "mean")).reset_index()
    csv(m, "qualidade/cobertura_mensal.csv", 4)


if __name__ == "__main__":
    main()
