"""Escreve o relatório. Todos os números vêm dos CSVs em resultados/; nada é digitado à mão.

Gera relatorio/relatorio.md (para o GitHub) e relatorio/relatorio.html (um arquivo só, com as figuras embutidas).
"""
from __future__ import annotations

import base64
import re

import markdown
import pandas as pd
from markdown.extensions.toc import slugify_unicode

from .caminhos import RAIZ, RELATORIO, RESULTADOS
from .protocolo import NOMES, REGRAS

TF, AD = "teste_final", "adicional_2026"


def ler(nome: str) -> pd.DataFrame:
    return pd.read_csv(RESULTADOS / nome)


# ------------------------------------------------------------------ formatação brasileira
def nu(x, n: int = 2, sinal: bool = False) -> str:
    if x is None or pd.isna(x):
        return "–"
    x = round(float(x), n) + 0.0
    s = f"{abs(x):,.{n}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return ("−" if x < 0 else "+" if sinal and x > 0 else "") + s


def pc(x, n: int = 1, sinal: bool = False) -> str:
    return "–" if x is None or pd.isna(x) else nu(100 * x, n, sinal) + "%"


def usd(x, sinal: bool = False) -> str:
    s = nu(x, 0, sinal)
    return s if s == "–" else (s[0] + "US$\u00a0" + s[1:] if s[0] in "−+" else "US$\u00a0" + s)


def ic(a, b, f=nu, **k) -> str:
    return f"{f(a, **k)} a {f(b, **k)}"


def pv(p) -> str:
    return "–" if pd.isna(p) else nu(p, 3 if p < .1 else 2)


def tab(cab: list[str], linhas: list[list], esq: int = 1) -> str:
    al = ["---"] * esq + ["---:"] * (len(cab) - esq)
    return "\n".join(["| " + " | ".join(str(c) for c in l) + " |" for l in [cab, al, *linhas]])


def data(d: str) -> str:
    return f"{d[8:]}/{d[5:7]}/{d[:4]}"


# ------------------------------------------------------------------ tabelas
def principal(am: str) -> str:
    m = ler("principais/metricas.csv").query("amostra == @am").set_index("regra")
    c = ler("principais/contrastes_contra_A.csv").query("amostra == @am").set_index("contraste")
    l = []
    for r in REGRAS:
        x, k = m.loc[r], c.loc[f"{r}-A"] if r != "A" else None
        l.append([f"**{r}** · {NOMES[r]}", nu(x.trades, 0), pc(x.exposicao_media, 0), pc(x.cagr), nu(x.sharpe), nu(k.dif, sinal=True) if r != "A" else "–", ic(k.ic_inf, k.ic_sup) if r != "A" else "–",
                  pv(k.p_holm) if r != "A" else "–", pc(x.drawdown_max), pc(x.taxa_acerto), nu(x.razao_ganho_perda), pc(x.expectativa, 2, True)])
    return tab(["Regra", "Operações", "Exposição média", "CAGR", "Sharpe líquido", "Δ Sharpe contra A", "IC 95% da Δ", "p ajustado", "Drawdown máximo", "Taxa de acerto", "Ganho/perda", "Expectativa por operação"], l)


def complementar(am: str) -> str:
    m = ler("principais/metricas.csv").query("amostra == @am").set_index("regra")
    return tab(["Regra", "Retorno total", "Volatilidade anual", "Sortino", "Calmar", "Profit factor", "Giro anual", "Pior sequência de perdas", "Maior tempo em drawdown", "Soma dos 10 maiores ganhos", "Lucro sem esses 10"],
               [[r, pc(x.retorno_total), pc(x.vol_anual), nu(x.sortino), nu(x.calmar), nu(x.fator_lucro), nu(x.giro_anual, 1) + "×", nu(x.pior_sequencia, 0), nu(x.duracao_drawdown, 0) + " pregões",
                 usd(x.dez_maiores), usd(x.lucro_sem_dez_maiores)] for r, x in m.iterrows()])


def por_ano() -> str:
    a = ler("principais/resultados_por_ano.csv")
    l = []
    for ano, g in a.groupby("ano"):
        g = g.set_index("regra")
        rot = f"{ano} (desde 17/out)" if ano == 2022 else f"{ano} (até 24/dez)" if ano == 2026 else str(ano)
        l.append([rot] + [pc(g.retorno[r]) for r in REGRAS] + [pc(g.retorno_spy.iloc[0]), pc(g.retorno_caixa.iloc[0])])
    return tab(["Ano", *REGRAS, "SPY", "Caixa"], l)


def sharpes() -> str:
    q = ler("principais/sharpe_ic.csv").set_index(["amostra", "regra"])
    return tab(["Regra", "Sharpe no teste final", "IC 95%", "Sharpe em 2026", "IC 95%"],
               [[r, *(v for am in (TF, AD) for v in (nu(q.sharpe[(am, r)]), ic(q.ic_inf[(am, r)], q.ic_sup[(am, r)])))] for r in REGRAS])


def contra_referencia(am: str) -> str:
    m = ler("principais/metricas.csv").query("amostra == @am").set_index("regra")
    f = ler("principais/referencias.csv").query("amostra == @am").set_index("serie")
    c = ler("principais/contrastes_contra_referencias.csv").query("amostra == @am and referencia == 'SPY com a mesma exposição'").set_index("regra")
    l = []
    for r in REGRAS:
        x, z = m.loc[r], f.loc[f"SPY com a exposição de {r}"]
        l.append([r, pc(x.exposicao_media, 0), *(f"{g(x[k])} / {g(z[k])}" for k, g in (("retorno_total", pc), ("vol_anual", pc), ("drawdown_max", pc), ("sharpe", nu))),
                  nu(c.dif[r], sinal=True), ic(c.ic_inf[r], c.ic_sup[r])])
    return tab(["Regra", "Exposição média", "Retorno total: regra / SPY", "Volatilidade: regra / SPY", "Drawdown máximo: regra / SPY", "Sharpe: regra / SPY", "Diferença de Sharpe", "IC 95%"], l)


def ordens(am: str) -> str:
    o = ler("principais/ordens_resumo.csv").query("amostra == @am")
    por = lambda d: d.groupby("regra").ordens.sum().reindex(REGRAS, fill_value=0)
    ok = o[o.situacao == "executada"]
    nomes = [("Compradas", ok), ("… com tamanho reduzido por falta de caixa", ok[ok.limite == "caixa"]), ("… com tamanho reduzido pela liquidez", ok[ok.limite == "liquidez"]),
             ("Recusadas por falta de vaga", o[o.situacao == "recusada_sem_vaga"]), ("Ignoradas: ação já na carteira", o[o.situacao == "ignorada_papel_em_carteira"]),
             ("Ignoradas: outra classe da mesma empresa na carteira", o[o.situacao == "ignorada_empresa_em_carteira"]), ("Canceladas: ação não abriu no dia seguinte", o[o.situacao == "cancelada_abertura_inviavel"])]
    assert set(o.situacao) <= {"executada", "recusada_sem_vaga", "ignorada_papel_em_carteira", "ignorada_empresa_em_carteira", "cancelada_abertura_inviavel"}
    return tab(["Destino do sinal", *REGRAS], [[n, *(nu(v, 0) for v in por(d))] for n, d in nomes])


def alfas(am: str) -> str:
    a = ler("principais/alfa_fatores.csv").query("amostra == @am").set_index("regra")
    return tab(["Regra", "Alfa ao ano", "IC 95%", "Estatística t", "Beta de mercado", "R²"],
               [[r, pc(x.alfa_anual, sinal=True), ic(x.ic_inf, x.ic_sup, pc), nu(x.t), nu(x["beta_Mkt-RF"]), nu(x.r2)] for r, x in a.iterrows()])


def custos() -> str:
    c = ler("custos/cenarios.csv").query("amostra == @TF").set_index(["regra", "pb_por_lado"])
    e = ler("custos/custo_de_equilibrio.csv").query("amostra == @TF").set_index("regra")
    eq = lambda v: "nem com custo zero" if pd.isna(v) else nu(v, 0) + " pb"
    return tab(["Regra", *(f"Sharpe a {p} pb" for p in (0, 5, 10, 25, 50)), "CAGR a 0 pb", "CAGR a 10 pb", "CAGR a 50 pb", "Equilíbrio por operação", "Equilíbrio do Sharpe"],
               [[r, *(nu(c.sharpe[(r, p)]) for p in (0, 5, 10, 25, 50)), *(pc(c.cagr[(r, p)]) for p in (0, 10, 50)), eq(e.pb_operacao[r]), eq(e.pb_sharpe[r])] for r in REGRAS])


def consumo() -> str:
    c = ler("custos/cenarios.csv").query("amostra == @TF and pb_por_lado == 10").set_index("regra")
    return tab(["Regra", "Lucro das operações sem custo", "Custos pagos a 10 pb", "Parte do lucro bruto consumida", "Pontos de CAGR perdidos"],
               [[r, usd(x.lucro_bruto_usd), usd(x.custos_usd), pc(x.parcela_do_lucro_bruto_consumida, 0) if x.lucro_bruto_usd > 0 else "não havia lucro", nu(100 * x.cagr_perdido_com_custos, 1)] for r, x in c.iterrows()])


def eventos10(am: str) -> str:
    e = ler("eventos/resumo_por_horizonte.csv").query("amostra == @am and h == 10").set_index("regra")
    return tab(["Regra", "Sinais", "Observados", "Censurados", "Média líquida", "IC 95%", "Mediana", "Acerto", "Percentil 5", "Percentil 95", "MAE média", "MFE média", "Excesso sobre o SPY", "IC 95% do excesso"],
               [[r, nu(x.sinais, 0), nu(x.observados, 0), nu(x.censurados, 0), pc(x.media, 2, True), ic(x.ic_inf, x.ic_sup, pc, n=2), pc(x.mediana, 2, True), pc(x.taxa_acerto), pc(x.p5), pc(x.p95), pc(x.mae_medio),
                 pc(x.mfe_medio), pc(x.excesso_spy, 2, True), ic(x.exc_ic_inf, x.exc_ic_sup, pc, n=2)] for r, x in e.iterrows()])


def horizontes(am: str) -> str:
    e = ler("eventos/resumo_por_horizonte.csv").query("amostra == @am").set_index(["regra", "h"])
    return tab(["Regra", *(f"{h} pregão" if h == 1 else f"{h} pregões" for h in (1, 3, 5, 10, 20))],
               [[r, *(f"{pc(e.media[(r, h)], 2, True)} ({pc(e.excesso_spy[(r, h)], 2, True)})" for h in (1, 3, 5, 10, 20))] for r in REGRAS])


def aceitos() -> str:
    a = ler("eventos/aceitos_contra_descartados_mesma_data.csv").query("h == 10")
    l = []
    for am, nome in ((TF, "Teste final"), (AD, "2026")):
        for x in a[a.amostra == am].itertuples():
            l.append([x.regra, nome, nu(x.datas_com_ambos, 0), pc(x.media_aceitos, 2, True), pc(x.media_descartados, 2, True), nu(100 * x.diferenca, 2, True) + " p.p.", ic(100 * x.ic_inf, 100 * x.ic_sup)])
    return tab(["Filtro", "Período", "Datas com os dois grupos", "Média dos aceitos", "Média dos descartados", "Diferença", "IC 95% (p.p.)"], l, esq=2)


def distribuicao() -> str:
    d = ler("eventos/distribuicao_aceitos_descartados.csv").query("amostra == @TF and h == 10")
    return tab(["Filtro", "Sinais de A", "Quantidade", "Média", "Percentil 5", "Percentil 25", "Mediana", "Percentil 75", "Percentil 95", "Acerto"],
               [[x.regra, x.grupo, nu(x.n, 0), pc(x.media, 2, True), pc(x.p5), pc(x.p25), pc(x.mediana, 2, True), pc(x.p75), pc(x.p95), pc(x.taxa_acerto)] for x in d.itertuples()], esq=2)


def reteste(am: str) -> tuple[str, str]:
    e = ler("eventos/e_contra_a_por_rompimento.csv").query("amostra == @am")
    t1 = tab(["Política", "Média", "IC 95%", "Mediana", "Percentil 5", "Percentil 95"],
             [[x.politica, pc(x.media, 2, True), ic(x.ic_inf, x.ic_sup, pc, n=2), pc(x.mediana, 2, True), pc(x.p5), pc(x.p95)] for x in e.itertuples()])
    d = ler("eventos/e_decomposicao.csv").query("amostra == @am and grupo != 'abertura_inviavel'").set_index("grupo")
    nomes = dict(comprado="Voltou ao nível e E comprou", cancelado="Furou o nível e E desistiu", expirado="Subiu sem voltar e E perdeu o movimento")
    t2 = tab(["O que aconteceu", "Parcela dos rompimentos", "Comprar logo (A) rendeu", "Esperar (E) rendeu", "Efeito na média geral"],
             [[n, pc(d.parcela[g]), pc(d.ret_a[g], 2, True), pc(d.ret_e[g], 2, True), nu(100 * d.contribuicao_na_diferenca[g], 2, True) + " p.p."] for g, n in nomes.items()])
    return t1, t2


def acompanhamento_e() -> str:
    r = ler("principais/retestes_resumo.csv").pivot(index="resultado", columns="amostra", values="rompimentos").fillna(0)
    n = ler("principais/metricas.csv").query("regra == 'E'").set_index("amostra").trades
    nomes = [("comprado", "Reteste válido: vira sinal de E"), ("cancelado_minima", "Cancelado: mínima furou a faixa"), ("cancelado_fechamento", "Cancelado: fechou abaixo da resistência"),
             ("expirado", "Expirado: cinco pregões sem reteste"), ("confirmado_inelegivel", "Confirmado, mas fora do universo naquele dia"), ("fronteira", "Interrompido pelo fim da amostra")]
    l = [[n, nu(r[TF].get(k, 0), 0), nu(r[AD].get(k, 0), 0)] for k, n in nomes]
    return tab(["Destino do rompimento", "Teste final", "2026"], [*l, ["**Total acompanhado**", nu(r[TF].sum(), 0), nu(r[AD].sum(), 0)], ["Compras feitas pela carteira E", nu(n[TF], 0), nu(n[AD], 0)]])


def swing(am: str) -> str:
    m = ler("secundarios/swing_metricas.csv").query("amostra == @am").set_index("regra")
    c = ler("secundarios/swing_contrastes_contra_A.csv").query("amostra == @am").set_index("contraste")
    l = []
    for r, x in m.iterrows():
        k = c.loc[f"{r}-A"] if r != "A" else None
        l.append([r, nu(x.trades, 0), pc(x.cagr), nu(x.sharpe), nu(k.dif, sinal=True) if r != "A" else "–", ic(k.ic_inf, k.ic_sup) if r != "A" else "–", pc(x.drawdown_max), pc(x.taxa_acerto), nu(x.R_medio, 2, True),
                  f"{nu(x.perdas_maiores_que_1R_em_gap, 0)} ({pc(x.parcela_em_gap)})", nu(x.pior_R) + "R"])
    return tab(["Regra", "Operações", "CAGR", "Sharpe", "Δ Sharpe contra A", "IC 95%", "Drawdown máximo", "Acerto", "Resultado médio em R", "Perdas acima de 1R em gap", "Pior operação"], l)


def risco(am: str) -> str:
    m = ler("secundarios/risco.csv").query("amostra == @am").set_index(["regra", "orcamento"])
    q = (.005, .01, .015)
    return tab(["Regra", *(f"{n} · {pc(o)}" for o in q for n in ("Sharpe", "Risco efetivo", "Ordens limitadas"))],
               [[r, *(v for o in q for v in (nu(m.sharpe[(r, o)]), pc(m.risco_efetivo_medio[(r, o)], 2), pc(m.limitadas[(r, o)], 0)))] for r in REGRAS])


def intradiario() -> str:
    e = ler("secundarios/intradiario_eventos.csv").query("amostra == @TF and h == 10")
    return tab(["Grupo de gatilhos", "Sinais", "Média líquida em 10 pregões", "IC 95%", "Excesso sobre o SPY"],
               [[x.grupo[0].upper() + x.grupo[1:], nu(x.sinais, 0), pc(x.media, 2, True), ic(x.ic_inf, x.ic_sup, pc, n=2), pc(x.excesso_spy, 2, True)] for x in e.itertuples()])


def dez_mais() -> str:
    d = ler("robustez/dez_mais_negociadas.csv").query("amostra == @TF")
    return tab(["Compra entre as dez mais negociadas do dia", "Entradas", "Média líquida em 10 pregões", "IC 95%", "Excesso sobre o SPY"],
               [[x.grupo[0].upper() + x.grupo[1:], nu(x.entradas, 0), pc(x.ret10_medio, 2, True), ic(x.ic_inf, x.ic_sup, pc, n=2), pc(x.excesso10_spy, 2, True)] for x in d.itertuples()])


def regimes(am: str, col: str, f) -> str:
    d = ler("secundarios/regimes.csv").query("amostra == @am")
    q = ler("secundarios/regimes_dias.csv").set_index("amostra").loc[am]
    ordem = ["Todos", "SPY acima da SMA200", "SPY abaixo da SMA200", "VIX no tercil baixo", "VIX no tercil médio", "VIX no tercil alto"]
    p = d.pivot(index="regime", columns="regra", values=col)
    return tab(["Regime na véspera do rompimento", "Pregões", *REGRAS], [[r, nu(q[r], 0) if r != "Todos" else nu(q.iloc[:2].sum(), 0), *(f(p.loc[r, x]) for x in REGRAS)] for r in ordem])


def calendario(am: str) -> str:
    d = ler("robustez/calendario_por_atraso.csv").query("amostra == @am")
    c = ler("robustez/calendario_onze_contas_somadas.csv").query("amostra == @am").set_index("contraste")
    l = []
    for r in REGRAS[1:]:
        v, k = d[d.regra == r].dif_sharpe_contra_A.to_numpy(), c.loc[f"{r}-A"]
        l.append([r, nu(v[0], sinal=True), nu(v.min(), sinal=True), nu(v.max(), sinal=True), nu(v.mean(), sinal=True), nu(k.dif, sinal=True), ic(k.ic_inf, k.ic_sup), pv(k.p_holm)])
    return tab(["Regra", "Δ Sharpe no início registrado", "Menor das 11", "Maior das 11", "Média das 11", "11 contas somadas", "IC 95%", "p ajustado"], l)


def inicios(am: str) -> tuple[pd.DataFrame, float, float]:
    """Retorno total por data de início, na janela comum às 11 contas, e o do caixa e do SPY na mesma janela."""
    c = ler("robustez/calendario_por_atraso.csv").query("amostra == @am")
    n = c.atraso.nunique()
    x = ler("principais/referencias_retorno_diario.csv").query("amostra == @am").iloc[n - 1:]
    cx, spy = ((1 + x[k]).prod() - 1 for k in ("caixa_rf", "spy_comprado"))
    g = c.groupby("regra")
    d = g.retorno_total.agg(registrado="first", menor="min", maior="max", media="mean")
    d["sobre_caixa"], d["sobre_spy"] = (g.retorno_total.agg(lambda v, z=z: int((v > z).sum())) for z in (cx, spy))
    d["sobre_a"], d["media_dif"] = g.dif_sharpe_contra_A.agg(lambda v: int((v > 0).sum())), g.dif_sharpe_contra_A.mean()
    pat = ler("principais/patrimonio_diario.csv").query("amostra == @am and regra == 'A'").patrimonio.to_numpy()
    assert abs(pat[-1] / pat[n - 1] - 1 - d.registrado["A"]) < 1e-5          # mesma janela da simulação
    return d, cx, spy


def tabela_inicios(am: str) -> str:
    d, _, _ = inicios(am)
    n = ler("robustez/calendario_por_atraso.csv").atraso.nunique()
    return tab(["Regra", "Início registrado", "Menor", "Maior", "Média", "Datas acima do caixa", "Datas acima do SPY", "Datas com Sharpe acima da regra A"],
               [[r, pc(x.registrado), pc(x.menor), pc(x.maior), pc(x.media), f"{x.sobre_caixa:.0f} de {n}", f"{x.sobre_spy:.0f} de {n}", f"{x.sobre_a:.0f} de {n}" if r != "A" else "–"] for r, x in d.iterrows()])


def auditadas() -> str:
    d = ler("auditoria/cinco_operacoes_por_regra.csv")
    return tab(["Regra", "Ativo", "Rompimento", "Compra", "Venda", "Resistência", "Preço de compra", "Preço de venda", "Resultado", "Confere?"],
               [[x.regra, x.ticker, data(x.data_rompimento), data(x.data_entrada), data(x.data_saida), nu(x.resistencia), nu(x.abertura_entrada), nu(x.preco_saida), usd(x.resultado_refeito),
                 "sim" if x.regra_confirmada and x.elegivel and x.diferencas < 1e-6 else "NÃO"] for x in d.itertuples()], esq=2)


# ------------------------------------------------------------------ texto
def texto() -> str:
    M = ler("principais/metricas.csv").set_index(["amostra", "regra"])
    C = ler("principais/contrastes_contra_A.csv").set_index(["amostra", "contraste"])
    F = ler("principais/referencias.csv").set_index(["amostra", "serie"])
    R = ler("principais/contrastes_contra_referencias.csv").set_index(["amostra", "regra", "referencia"])
    S = ler("principais/sharpe_ic.csv").set_index(["amostra", "regra"])
    K = ler("custos/cenarios.csv").set_index(["amostra", "regra", "pb_por_lado"])
    KC = ler("custos/contrastes_por_custo.csv").set_index(["amostra", "contraste", "pb_por_lado"])
    EV = ler("eventos/resumo_por_horizonte.csv").set_index(["amostra", "regra", "h"])
    AC = ler("eventos/aceitos_contra_descartados_mesma_data.csv").set_index(["amostra", "regra", "h"])
    PE = ler("eventos/e_contra_a_por_rompimento.csv").set_index(["amostra", "politica"])
    DE = ler("eventos/e_decomposicao.csv").set_index(["amostra", "grupo"])
    AT = ler("eventos/atr_depois_do_sinal.csv").set_index(["amostra", "grupo"])
    RG = ler("secundarios/regimes.csv").set_index(["amostra", "regime", "regra"])
    SW = ler("secundarios/swing_contrastes_contra_A.csv").set_index(["amostra", "contraste"])
    SM = ler("secundarios/swing_metricas.csv").set_index(["amostra", "regra"])
    IM = ler("secundarios/intradiario_metricas.csv").set_index("amostra")
    IO = ler("secundarios/intradiario_operacoes.csv").query("amostra == @TF")
    RI = ler("secundarios/risco.csv").query("amostra == @TF")
    CA = ler("robustez/calendario_por_atraso.csv").query("amostra == @TF and regra == 'E'")
    CS = ler("robustez/calendario_onze_contas_somadas.csv").set_index(["amostra", "contraste"])
    AQ = ler("robustez/alvos_de_aquisicao.csv").query("base == 'operações'").set_index(["amostra", "regra"])
    AL = ler("principais/alfa_fatores.csv").set_index(["amostra", "regra"])
    SI = ler("principais/sinais_resumo.csv").set_index(["amostra", "regra"])
    CJ = ler("custos/caixa_sem_remuneracao.csv").set_index(["amostra", "regra"])
    V5 = ler("auditoria/abertura_contra_vwap5.csv").set_index(["amostra", "regra"])
    VC = ler("auditoria/contrastes_com_vwap5.csv").set_index(["amostra", "contraste"])
    RE = ler("auditoria/reconciliacao.csv")
    FU = ler("auditoria/futuro_perturbado.csv")
    AU = ler("auditoria/cinco_operacoes_por_regra.csv")
    IR = ler("auditoria/inferencia_refeita.csv")
    OP = ler("principais/operacoes.csv")
    Q = ler("qualidade/resumo.csv").set_index("item").valor
    ANO = ler("principais/resultados_por_ano.csv").set_index(["ano", "regra"])

    a, e, a26 = M.loc[(TF, "A")], M.loc[(TF, "E")], M.loc[(AD, "A")]
    spy, cx, spy26, cx26 = (F.loc[(am, x)] for am in (TF, AD) for x in ("SPY comprado", "Caixa (RF)"))
    ref_a, ref_a0 = F.loc[(TF, "SPY com a exposição de A")], F.loc[(TF, "SPY com a exposição de A, sem custo")]
    ea, ea26 = C.loc[(TF, "E-A")], C.loc[(AD, "E-A")]
    dif, comp = PE.loc[(TF, "E − A")], DE.loc[(TF, "comprado")]
    evA = EV.loc[(TF, "A", 10)]
    fase = CA.dif_sharpe_contra_A.to_numpy()
    term = OP[OP.motivo == "evento_terminal"].ret_liquido
    adm = OP[(OP.motivo == "saida_administrativa_fronteira") & (OP.amostra == TF)]
    lucro_dez = IO.groupby("ticker").resultado.sum().nlargest(3).index.tolist()
    pior25 = [ANO.retorno[(2025, r)] for r in "ABCD"]
    r15 = RI[RI.orcamento == .015]
    pico_d = ler("principais/patrimonio_diario.csv").query("amostra == @AD and regra == 'D'").ret.abs().max()
    (IN, cx_i, spy_i), (IN26, _, _) = inicios(TF), inicios(AD)
    ia, ie = IN.loc["A"], IN.loc["E"]
    refe = lambda am, r: R.loc[(am, r, "SPY com a mesma exposição")]
    pp = lambda x, y: ic(100 * x, 100 * y) + " p.p."

    # afirmações do texto que dependem dos números: se um dado mudar, o relatório para aqui em vez de mentir
    assert len(AU) == 30 and (AU.regra_confirmada & AU.elegivel & (AU.diferencas < 1e-6)).all()
    assert FU[["sinais_iguais", "ordens_iguais", "patrimonio_igual", "futuro_mudou"]].all().all()
    assert (IR.dif - IR.dif_refeita).abs().max() < 1e-5 and ((IR.p_holm < .05) == (IR.p_holm_refeito < .05)).all()
    assert ia.sobre_spy == 0 and ie.sobre_a == ie.sobre_caixa == len(fase) and IN26.sobre_a["E"] < 6 and abs(ia.media - cx_i) < .05
    assert RE.caixa_minimo.min() > -.01 and RE.empresas_sobrepostas.sum() == 0 and RE.erro_max_reconstrucao_usd.max() < .01
    assert fase[0] == fase.max() and C.loc[TF].query("p_holm < .05").index.tolist() == ["E-A"] and not (C.loc[AD].p_holm < .05).any()
    assert KC.loc[(TF, "E-A", 50)].p_holm > .05 and all(K.cagr[(TF, r, 50)] < 0 for r in "ABCDF") and 0 < K.cagr[(TF, "E", 50)] < cx.cagr
    assert all(M.sharpe[(TF, r)] < spy.sharpe for r in REGRAS) and all(R.ic_inf[(TF, r, x)] < 0 for r in REGRAS for x in ("SPY comprado", "SPY com a mesma exposição"))
    assert e.cagr > spy.cagr and e.vol_anual > spy.vol_anual and a.cagr < 0 < a26.cagr and a26.retorno_total > spy26.retorno_total
    assert all(EV.excesso_spy[(TF, r, 10)] < 0 for r in REGRAS) and (RG.loc[TF].excesso10_spy < 0).all()
    assert all(ANO.retorno[(x, "E")] > 0 for x in (2022, 2023, 2024, 2025)) and max(pior25) < -.15 and ANO.retorno[(2025, "F")] > 0
    assert M.lucro_sem_dez_maiores[(TF, "B")] < 0 > M.lucro_sem_dez_maiores[(TF, "F")] and 0 < M.lucro_sem_dez_maiores[(TF, "E")] < .5 * M.lucro_liquido[(TF, "E")]
    assert all(M.lucro_sem_dez_maiores[(AD, r)] < 0 for r in REGRAS) and .45 < M.vol_anual[(TF, "F")] / a.vol_anual < .55
    assert set(AL.loc[TF].query("ic_sup < 0").index) == {"A", "C", "D", "F"} and AL.ic_inf[(TF, "E")] < 0 < AL.alfa_anual[(TF, "E")]
    assert abs(dif.media) < 5e-4 and AC.ic_sup[(TF, "D", 10)] < 0 and all(AC.ic_inf[(TF, r, 10)] < 0 < AC.ic_sup[(TF, r, 10)] for r in "BCF")
    assert "SDOT" in set(ler("auditoria/saltos_em_posicao.csv").query("amostra == @AD and regra == 'D'").ticker)
    assert SW.ic_inf[(TF, "E-A")] < 0 and SM.taxa_acerto.loc[TF].between(.35, .45).all() and CS.p_holm[(TF, "E-A")] > .05

    t_e, t_d = reteste(TF)
    md = f"""# Rompimentos de 20 pregões em ações dos EUA: o que o teste mostrou

Teste final de {data(a.inicio)} a {data(a.fim)}. Seis contas separadas de US$ 100 mil, custo de 10 pontos-base por lado, saída fixa após 10 pregões.

{principal(TF)}

No mesmo período, o caixa rendeu {pc(cx.cagr)} ao ano e o SPY comprado, {pc(spy.cagr)} ao ano, com Sharpe de {nu(spy.sharpe)}.

**Como ler a tabela**

- **Exposição média:** parte do patrimônio aplicada em ações, na média dos dias.
- **CAGR** (*compound annual growth rate*): retorno anual composto.
- **Sharpe:** retorno acima do caixa dividido pela oscilação da carteira. Abaixo de zero, a carteira rendeu menos que o caixa.
- **Δ Sharpe contra A:** Sharpe da regra menos o Sharpe da regra A. É a medida principal do estudo.
- **IC 95%** (intervalo de confiança): faixa de valores compatíveis com os dados. Se inclui o zero, a diferença pode ser acaso.
- **p ajustado:** chance de aparecer uma diferença desse tamanho se ela não existisse, já corrigida pelas cinco comparações (método de Holm). O limite usual é 0,05.
- **Drawdown:** queda desde o pico anterior do patrimônio.
- **Ganho/perda:** ganho médio dividido pela perda média.
- **Expectativa:** retorno líquido médio por operação.
- **Ponto-base (pb):** 0,01%. **SPY:** fundo que replica o índice S&P 500. **p.p.:** ponto percentual.

**O que cada regra compra**

- **Regra A:** a ação que fechou acima da maior máxima dos 20 pregões anteriores. Essa máxima é a "resistência".
- **Regra B:** o mesmo, só se o volume do dia for pelo menos o dobro da média dos 20 pregões anteriores.
- **Regra C:** o mesmo, só se o fechamento estiver acima das médias de 50 e de 200 pregões.
- **Regra D:** o mesmo, só se a ação vinha calma: ATR (*average true range*, a amplitude média diária) pelo menos 20% abaixo do seu próprio nível recente.
- **Regra E:** não compra no rompimento. Espera até cinco pregões o preço voltar à resistência e se sustentar nela.
- **Regra F:** o mesmo que a regra A, só se a ação passou os 15 pregões anteriores de lado, numa faixa de até 8%.

Todas compram na abertura do pregão seguinte à confirmação e vendem dez pregões depois.

## Conclusão

No teste final, comprar rompimentos de 20 pregões não compensou, e nenhum dos cinco filtros melhorou a regra simples de forma robusta.

- **A regra A, a mais simples, rendeu {pc(a.retorno_total)}**, contra {pc(cx.retorno_total, sinal=True)} do caixa e {pc(spy.retorno_total, sinal=True)} do SPY. O número depende muito do dia em que a conta começa: em {len(fase)} datas de início, foi de {pc(ia.menor)} a {pc(ia.maior, sinal=True)}. Em nenhuma alcançou o SPY.
- **A regra E, do reteste, foi a única com diferença estatística:** Δ Sharpe de {nu(ea.dif, sinal=True)}, com p ajustado de {pv(ea.p_holm)}. Ela também ficou acima da regra A nas {len(fase)} datas de início. Três checagens, porém, enfraquecem o resultado:
    - a data registrada foi a mais favorável das {len(fase)}: na média a vantagem cai para {nu(ie.media_dif, sinal=True)}, e somando as contas ela deixa de ser significativa;
    - nos mesmos {nu(dif.rompimentos, 0)} rompimentos, esperar o reteste rendeu praticamente o mesmo que comprar logo;
    - em 2026 a diferença foi de {nu(ea26.dif)}, num intervalo largo demais para confirmar ou descartar.
- **Nenhuma regra superou o SPY com evidência estatística.** A regra E chegou mais perto: rendeu {pc(e.cagr)} ao ano, contra {pc(spy.cagr)}, mas oscilou mais, e o Sharpe ficou em {nu(e.sharpe)}, contra {nu(spy.sharpe)}.

As outras datas de início são uma checagem que fiz depois de ver o resultado, fora do protocolo.

**Cobertura menor que a pedida.** O plano de dados entrega cinco anos, e a decisão foi usar só eles. Desenvolvimento (2010–2018) e validação (2019–2021) ficaram sem resultado. O teste final começa em outubro de 2022, e não em janeiro, porque antes disso faltam os 200 pregões de histórico exigidos. São {nu(a.pregoes / 252, 1)} anos, tempo curto para separar diferenças pequenas do acaso.

@@INDICE@@

## Respostas às cinco perguntas

### 1. A estratégia de 20 pregões superou o caixa e o SPY com exposição comparável?

Não.

{tab(["", "Retorno total", "CAGR", "Sharpe", "Drawdown máximo"], [["Regra A", pc(a.retorno_total), pc(a.cagr), nu(a.sharpe), pc(a.drawdown_max)], ["Caixa", pc(cx.retorno_total), pc(cx.cagr), "indefinido", "0,0%"], ["SPY com a mesma exposição da regra A", pc(ref_a.retorno_total), pc(ref_a.cagr), nu(ref_a.sharpe), pc(ref_a.drawdown_max)], ["SPY comprado", pc(spy.retorno_total), pc(spy.cagr), nu(spy.sharpe), pc(spy.drawdown_max)]])}

O Sharpe da regra A ficou {nu(abs(refe(TF, "A").dif))} abaixo do SPY com a mesma exposição (IC de {ic(refe(TF, "A").ic_inf, refe(TF, "A").ic_sup)}). Contra o caixa a evidência é mais fraca: o IC do Sharpe vai de {ic(S.ic_inf[(TF, "A")], S.ic_sup[(TF, "A")])}, então o período não prova que a regra perca sempre.

Olhar todos os {nu(evA.sinais, 0)} sinais, e não só os {nu(a.trades, 0)} comprados, leva à mesma resposta. Eles renderam em média {pc(evA.media, 2, True)} em 10 pregões, {nu(abs(100 * evA.excesso_spy))} p.p. a menos que o SPY nas mesmas datas (IC de {pp(evA.exc_ic_inf, evA.exc_ic_sup)}).

O resultado da conta depende muito do dia em que ela começa. Em {len(fase)} datas de início seguidas, a regra A rendeu entre {pc(ia.menor)} e {pc(ia.maior, sinal=True)}, em média {pc(ia.media, sinal=True)}: perto do caixa ({pc(cx_i)} no mesmo intervalo) e abaixo do SPY ({pc(spy_i)}) em todas.

Em 2026 a regra A rendeu {pc(a26.retorno_total)}, acima do SPY ({pc(spy26.retorno_total)}) e do caixa ({pc(cx26.retorno_total)}). É menos de um ano, e a diferença de Sharpe contra o SPY com a mesma exposição pode ser zero ({nu(refe(AD, "A").dif, sinal=True)}, IC de {ic(refe(AD, "A").ic_inf, refe(AD, "A").ic_sup)}).

### 2. Qual filtro acrescentou retorno ajustado ao risco e qual apenas reduziu a exposição?

Só a regra E passou no critério estatístico depois das cinco comparações, com as ressalvas acima. Nenhuma outra se distingue da regra A.

- **Regra E, reteste:** Δ Sharpe de {nu(ea.dif, sinal=True)} (IC de {ic(ea.ic_inf, ea.ic_sup)}). Contra o SPY com a mesma exposição, a diferença é de {nu(refe(TF, "E").dif, sinal=True)} e pode ser zero (IC de {ic(refe(TF, "E").ic_inf, refe(TF, "E").ic_sup)}).
- **Regra B, volume:** Δ de {nu(C.dif[(TF, "B-A")], sinal=True)}, compatível com zero (IC de {ic(C.ic_inf[(TF, "B-A")], C.ic_sup[(TF, "B-A")])}), e invertida em 2026 ({nu(C.dif[(AD, "B-A")])}). Nas mesmas datas, os sinais com volume alto renderam o mesmo que os rejeitados.
- **Regra C, tendência:** igual à regra A ({nu(C.dif[(TF, "C-A")], sinal=True)}). O filtro aceita {pc(SI.sinais[(TF, "C")] / SI.sinais[(TF, "A")], 0)} dos sinais, então muda pouco.
- **Regra D, contração do ATR:** a única que reduziu a exposição de verdade ({pc(M.exposicao_media[(TF, "D")], 0)}, contra {pc(a.exposicao_media, 0)} da regra A), e ainda piorou o resultado: {pc(M.cagr[(TF, "D")])} ao ano.
- **Regra F, consolidação:** cortou a volatilidade pela metade ({pc(M.vol_anual[(TF, "F")])}, contra {pc(a.vol_anual)}) com a mesma exposição, mas rendeu menos que o caixa. Δ de {nu(C.dif[(TF, "F-A")], sinal=True)}, inconclusiva.

### 3. Esperar o reteste compensou os movimentos perdidos?

Não, quando se compara o mesmo rompimento nas duas políticas, com a mesma data de saída. Os dois efeitos se anulam:

{t_d}

Evitar os rompimentos que falharam ajudou, e perder os que dispararam custou quase o mesmo. A diferença média ficou em {nu(100 * dif.media, 2, True)} p.p. (IC de {pp(dif.ic_inf, dif.ic_sup)}). Quando a regra E não compra, o dinheiro rende juros de caixa: é o ganho pequeno que aparece nas duas últimas linhas.

As compras feitas no reteste também não foram melhores. O preço saiu, em média, {pc(abs(comp.desconto), 2)} {"acima" if comp.desconto > 0 else "abaixo"} da compra imediata, a taxa de acerto foi de {pc(comp.acerto_entrada)} (contra {pc(comp.acerto_a)} comprando logo) e a relação ganho/perda, de {nu(comp.razao_entrada)} (contra {nu(comp.razao_a)}).

### 4. O resultado depende de custos muito baixos, de um único período ou de poucos trades excepcionais?

Depende, em todas as regras que ganharam alguma coisa.

- **Custos:** mesmo sem custo nenhum, a regra A renderia só {pc(K.cagr[(TF, "A", 0)])} ao ano. A 50 pb por lado, só a regra E continua positiva, com {pc(K.cagr[(TF, "E", 50)])} ao ano, abaixo do caixa, e o p ajustado dela contra a regra A sobe para {pv(KC.p_holm[(TF, "E-A", 50)])}, acima do limite de 0,05.
- **Período:** as regras A, B, C e D perderam entre {pc(abs(max(pior25)), 0)} e {pc(abs(min(pior25)), 0)} em 2025. A regra E ficou positiva em todos os anos, mas a vantagem sobre a regra A não se repetiu em 2026.
- **Data de início:** é a maior fragilidade. Começar a conta de 1 a {len(fase) - 1} pregões depois muda o retorno total da regra A em até {nu(100 * (ia.maior - ia.menor), 0)} p.p. e reduz a vantagem da regra E, de {nu(fase[0], sinal=True)} para {nu(fase[1:].mean(), sinal=True)} em média.
- **Poucos trades:** sem as dez maiores operações, o lucro da regra B ({usd(M.lucro_liquido[(TF, "B")])}) vira prejuízo de {usd(abs(M.lucro_sem_dez_maiores[(TF, "B")]))}, e o da regra F também some. A regra E ainda ficaria com {usd(M.lucro_sem_dez_maiores[(TF, "E")])}, menos da metade do lucro total de {usd(M.lucro_liquido[(TF, "E")])}.

### 5. Quais hipóteses merecem acompanhamento e quais seguem inconclusivas?

**Nenhuma regra superou a regra A com robustez.**

- **Acompanhar com dados novos:** a regra E, como hipótese a confirmar e não como estratégia pronta. O desenho deveria diluir a data de início, por exemplo com {len(fase)} subcontas que começam em dias seguidos, e ser registrado antes.
- **Inconclusivas:** as regras B e F. A diferença muda de sinal entre os períodos, e o intervalo inclui zero.
- **Sem indício de utilidade:** a regra C, que se comporta como a regra A.
- **Indício contra:** a regra D como foi definida. Seus sinais renderam {nu(abs(100 * AC.diferenca[(TF, "D", 10)]))} p.p. a menos que os rejeitados nas mesmas datas (IC de {pp(AC.ic_inf[(TF, "D", 10)], AC.ic_sup[(TF, "D", 10)])}, sem correção por comparações múltiplas).

## Resultados completos do teste final

![Patrimônio das seis regras no teste final, comparado com a regra A e com o SPY na mesma exposição](figuras/patrimonio_teste_final.png)

![Drawdown das seis regras no teste final](figuras/drawdown_teste_final.png)

{complementar(TF)}

- **Sortino:** como o Sharpe, mas só conta a oscilação para baixo.
- **Calmar:** CAGR dividido pelo drawdown máximo.
- **Profit factor:** soma dos ganhos dividida pela soma das perdas. Abaixo de 1, perdeu dinheiro.
- **Giro anual:** quantas vezes a carteira é trocada por inteiro em um ano.

### Por ano

{por_ano()}

### Diferenças contra a regra A

![Diferença de Sharpe de cada regra contra a regra A, com intervalo de 95%, no teste final e em 2026](figuras/contrastes.png)

O Sharpe de cada regra, sozinho, também tem intervalo largo. Todos incluem o zero:

{sharpes()}

### Contra o SPY com a mesma exposição

A referência aplica em SPY o peso em ações que a carteira tinha no fechamento anterior e deixa o resto em caixa. O peso é reajustado a cada fechamento, com custo de 10 pb sobre o que muda. Sem esse custo, a referência da regra A renderia {pc(ref_a0.cagr)} ao ano em vez de {pc(ref_a.cagr)}.

{contra_referencia(TF)}

### Alfa

Alfa é o retorno que sobra depois de descontar a exposição a quatro fatores conhecidos: mercado, tamanho, valor e *momentum*. Os erros-padrão são HAC (*heteroskedasticity and autocorrelation consistent*), que toleram oscilação variável e dias seguidos parecidos. O alfa da regra E é positivo, mas indistinguível de zero. Os das regras A, C, D e F são negativos.

{alfas(TF)}

### Caixa sem remuneração

Se o dinheiro parado não rendesse nada, a regra E teria {pc(CJ.cagr[(TF, "E")])} ao ano em vez de {pc(e.cagr)}, e a regra D passaria de {pc(M.cagr[(TF, "D")])} para {pc(CJ.cagr[(TF, "D")])}.

## Custos: o que muda a 50 pb por lado

{custos()}

"Equilíbrio por operação" é o custo por lado que zera o ganho médio por operação. "Equilíbrio do Sharpe" é o que iguala a carteira ao caixa.

**A 50 pb por lado, cerca de 1% por operação de ida e volta:**

- Cinco das seis regras perdem dinheiro. A regra B vai de {pc(K.cagr[(TF, "B", 10)], sinal=True)} para {pc(K.cagr[(TF, "B", 50)])} ao ano, e a regra F, de {pc(K.cagr[(TF, "F", 10)], sinal=True)} para {pc(K.cagr[(TF, "F", 50)])}.
- A regra E cai de {pc(K.cagr[(TF, "E", 10)])} para {pc(K.cagr[(TF, "E", 50)])} ao ano, com Sharpe de {nu(K.sharpe[(TF, "E", 50)])}: praticamente o caixa.
- A diferença da regra E contra a regra A quase não muda ({nu(KC.dif[(TF, "E-A", 50)], sinal=True)}), porque as duas giram igual, mas o p ajustado passa de {pv(ea.p_holm)} para {pv(KC.p_holm[(TF, "E-A", 50)])}.

{consumo()}

## Qualidade dos sinais, sem o efeito da carteira

A carteira tem dez vagas e compra {pc(a.trades / evA.sinais)} dos sinais de A ({nu(a.trades, 0)} de {nu(evA.sinais, 0)}). O estudo de eventos olha todos: compra na abertura seguinte ao sinal e vende na abertura de *h* pregões depois, já com custos.

![Excesso médio de cada sinal sobre o SPY em 10 pregões](figuras/eventos.png)

**Retorno em 10 pregões, teste final**

{eventos10(TF)}

- **Censurados:** sinais cujo prazo passaria do fim da amostra. Os poucos que faltam para fechar a conta não tiveram abertura no dia seguinte.
- **MAE e MFE** (*maximum adverse* e *maximum favorable excursion*): o quanto o preço chegou a cair e a subir durante a operação.
- Os intervalos vêm de sorteios de blocos de 20 datas, porque os eventos não são independentes: {pc(evA.sobrepostos, 0)} dos sinais de A repetem uma empresa que já tinha sinalizado nos 10 pregões anteriores.

**Outros prazos: retorno líquido médio e, entre parênteses, excesso sobre o SPY**

{horizontes(TF)}

### Sinais aceitos contra descartados

**Nas mesmas datas, em 10 pregões**

{aceitos()}

Só a regra D mostra diferença no teste final, e ela é negativa.

**Distribuição completa no teste final, em 10 pregões**

{distribuicao()}

O filtro de volume escolhe ações mais agitadas: a faixa de resultados se alarga para os dois lados, e a média fica igual. Ele também reduz bastante os rompimentos que voltam a fechar abaixo da resistência em cinco pregões ({pc(RG.taxa_de_falha_5[(TF, "Todos", "B")], 0)}, contra {pc(RG.taxa_de_falha_5[(TF, "Todos", "A")], 0)} da regra A), mas falhar menos não significou ganhar mais.

### Reteste: os mesmos rompimentos, duas políticas

{t_e}

{acompanhamento_e()}

### A volatilidade se expande depois da contração?

Não. Cinco pregões depois do sinal, o ATR tinha subido em só {pc(AT.parcela_que_expandiu[(TF, "D aceitos")], 0)} dos sinais da regra D, contra {pc(AT.parcela_que_expandiu[(TF, "D descartados")], 0)} dos demais.

Um motivo aparece nas operações. Em {pc(AQ.some_em_126[(TF, "D")], 0)} das compras da regra D, a empresa deixou de negociar em até seis meses, quase sempre por aquisição. O preço fica colado no valor da oferta: a volatilidade cai porque o negócio está fechado, não porque uma alta se aproxima. Essas compras renderam perto de zero ({pc(AQ.ret_medio_some[(TF, "D")], 2)}); as outras perderam {pc(abs(AQ.ret_medio_demais[(TF, "D")]), 2)} em média.

## Bloco adicional: 2026

De {data(a26.inicio)} a {data(a26.fim)}. Este bloco não serviu para escolher nada e tem menos de um ano: os intervalos são enormes, e nenhuma diferença se distingue de zero depois do ajuste.

{principal(AD)}

O SPY comprado rendeu {pc(spy26.retorno_total)} e o caixa, {pc(cx26.retorno_total)}.

{complementar(AD)}

Sem as dez maiores operações, as seis regras teriam prejuízo em 2026. A oscilação da regra D vem quase toda de uma ação, a Sadot Group (SDOT), que chegou a mover a carteira {pc(pico_d, 0)} em um dia.

![Patrimônio das seis regras em 2026](figuras/patrimonio_2026.png)

![Drawdown das seis regras em 2026](figuras/drawdown_2026.png)

**Contra o SPY com a mesma exposição, 2026**

{contra_referencia(AD)}

**Sinais em 10 pregões, 2026**

{eventos10(AD)}

## Testes secundários

São diagnósticos previstos no protocolo. Nenhum mudou a análise principal.

### Saída com stop

Stop inicial a 2 ATR da entrada, depois elevado pela mínima dos dez pregões anteriores, com saída em no máximo 20 pregões. 1R é o risco inicial da operação: a distância até o stop vezes a quantidade.

{swing(TF)}

Com essa saída, a vantagem da regra E sobre a regra A cai de {nu(ea.dif, sinal=True)} para {nu(SW.dif[(TF, "E-A")], sinal=True)} e deixa de se distinguir de zero. Todas acertam menos, cerca de 4 em 10, e ganham mais quando acertam. O stop não limita a perda a 1R: entre {pc(SM.parcela_em_gap.loc[TF].min(), 0)} e {pc(SM.parcela_em_gap.loc[TF].max(), 0)} das operações abriram abaixo dele (gap) e perderam mais.

### Tamanho pela perda máxima planejada

Aqui o orçamento de risco é a perda planejada até o stop, não o peso da posição. "Ordens limitadas" são as que não puderam usar o orçamento por causa dos tetos de 10% do patrimônio, do caixa livre ou da liquidez.

{risco(TF)}

Os tetos mandam mais que o orçamento. A 1,5%, entre {pc(r15.limitadas.min(), 0)} e {pc(r15.limitadas.max(), 0)} das ordens foram limitadas, e o risco efetivo médio ficou entre {pc(r15.risco_efetivo_medio.min())} e {pc(r15.risco_efetivo_medio.max())}. Em {pc(r15.reduzidas_na_abertura.min(), 0)} a {pc(r15.reduzidas_na_abertura.max(), 0)} das ordens a abertura veio acima do fechamento usado no cálculo, e a quantidade foi reduzida para caber no dinheiro reservado.

### Rompimento intradiário, sem esperar o fechamento

Uma ordem de compra fica um centavo acima da resistência, enviada antes da abertura só para as vagas livres, pelas ações mais negociadas.

{tab(["Período", "Operações", "Exposição", "CAGR", "Sharpe", "Diferença contra a regra A", "Drawdown máximo"], [[n, nu(IM.trades[k], 0), pc(IM.exposicao_media[k], 0), pc(IM.cagr[k]), nu(IM.sharpe[k]), nu(IM.dif_sharpe_contra_A[k], sinal=True), pc(IM.drawdown_max[k])] for k, n in ((TF, "Teste final"), (AD, "2026"))])}

O Sharpe de {nu(IM.sharpe[TF])} chama a atenção, mas não vem do rompimento. As ordens só vão para as ações mais negociadas do mercado: foram {IO.ticker.nunique()} nomes em todo o período, com {lucro_dez[0]}, {lucro_dez[1]} e {lucro_dez[2]} à frente, e eles subiram muito. Comprar esses nomes em qualquer dia rendeu o mesmo que comprar quando o gatilho foi tocado:

{dez_mais()}

Olhando todos os papéis, e não só os dez maiores, o gatilho intradiário perde do SPY. Quase metade dos rompimentos tocados fecha de volta abaixo do nível, e isso só se sabe no fim do dia:

{intradiario()}

### Regimes de mercado

O regime é medido no fechamento anterior ao rompimento. SMA200 (*simple moving average*) é a média móvel simples de 200 pregões do SPY. O VIX é o índice de volatilidade esperada do S&P 500, dividido em três faixas pelos 252 pregões anteriores.

**Rompimentos que voltaram a fechar abaixo da resistência em até cinco pregões, teste final**

{regimes(TF, "taxa_de_falha_5", lambda v: pc(v, 0))}

**Excesso médio sobre o SPY em 10 pregões, teste final**

{regimes(TF, "excesso10_spy", lambda v: pc(v, 2, True))}

O excesso é negativo em todos os regimes e em todas as regras. São diagnósticos e não viram filtro.

## Checagens que fiz depois de ver os resultados

Elas não estavam no protocolo e não alteram a tabela principal. Servem para saber o quanto confiar nela. Além das duas abaixo, também são posteriores a tabela das dez ações mais negociadas e a contagem de empresas adquiridas na regra D.

**Sorte com a data de início.** Como a carteira compra uma fração mínima dos sinais, o dia em que começa muda quais ela pega. Repeti cada conta começando de 0 a {len(fase) - 1} pregões depois e comparei todas na mesma janela de datas.

![Diferença de Sharpe contra a regra A conforme a data de início da carteira](figuras/calendario.png)

{calendario(TF)}

Para a regra E, a diferença vai de {nu(fase.min(), sinal=True)} a {nu(fase.max(), sinal=True)}, e a data registrada deu o maior valor. Somando as {len(fase)} contas, ela cai para {nu(CS.dif[(TF, "E-A")], sinal=True)}, com p ajustado de {pv(CS.p_holm[(TF, "E-A")])}: positiva, mas não significativa após as cinco comparações.

Retorno total no teste final, conforme a data de início:

{tabela_inicios(TF)}

No mesmo intervalo, o caixa rendeu {pc(cx_i)} e o SPY comprado, {pc(spy_i)}. A regra E superou o caixa e a regra A em todas as datas, e o SPY em {ie.sobre_spy:.0f}. Em 2026 ela ficou acima da regra A em só {IN26.sobre_a["E"]:.0f} das {len(fase)}. A regra D não varia porque teve poucos sinais nas duas primeiras semanas. Depois delas, as {len(fase)} contas compram as mesmas ações.

**Preço de abertura.** A abertura diária é o primeiro negócio do dia, que nem sempre é um preço executável. Troquei as aberturas usadas nas carteiras pelo preço médio dos cinco primeiros minutos, ponderado por volume. O resultado quase não mudou: o Sharpe da regra E foi de {nu(V5.sharpe_abertura[(TF, "E")])} para {nu(V5.sharpe_vwap5[(TF, "E")])}, e a diferença contra a regra A, de {nu(ea.dif, sinal=True)} para {nu(VC.dif[(TF, "E-A")], sinal=True)}.

## Dados e execução

- **Fonte de preços:** Massive (antiga Polygon), barras diárias, de 30 minutos e de 1 minuto. São {nu(int(Q["pregões no painel"]), 0)} pregões, de {data(Q["primeiro pregão com dados"])} a {data(Q["último pregão com dados"])}, iguais ao calendário da NYSE (a bolsa de Nova York).
- **Universo:** ações ordinárias de empresas dos EUA na NYSE, Nasdaq e NYSE American, reconstruído dia a dia com o cadastro histórico. {nu(int(Q["papéis elegíveis em algum dia avaliado"]), 0)} papéis foram elegíveis em algum momento.
- **Só emissores dos EUA:** vale o último relatório periódico entregue à SEC (*Securities and Exchange Commission*, o órgão que fiscaliza o mercado de capitais dos EUA) até aquela data. Quem entrega 10-K e 10-Q é doméstico; quem entrega 20-F ou 40-F é estrangeiro e ficou fora.
- **Empresas que sumiram:** {nu(int(Q["papéis que deixaram de negociar antes do fim"]), 0)} papéis pararam de negociar antes do fim e permanecem até o último dia, inclusive os bancos que quebraram em 2023 (SVB, Signature e First Republic).
- **Volume:** a barra diária do fornecedor traz preços da sessão regular, mas volume do dia inteiro. Retirei o pré e o pós-mercado, em média {pc(float(Q["volume fora da sessão regular: média"]))} do volume.
- **Abertura:** coincide com a primeira barra regular de 30 minutos em {pc(float(Q["abertura diária igual à 1ª barra regular de 30 min"]), 2)} dos dias.
- **Desdobramentos:** {nu(int(Q["desdobramentos e grupamentos aplicados"].split()[0]), 0)} aplicados, sempre na base vigente em cada data, sem usar o futuro. Preços de execução são os da época.
- **Proventos:** dividendos reconhecidos na data ex e pagos na data de pagamento. {Q["cisões creditadas"]} cisões creditadas pelo valor da empresa filha.
- **Caixa (RF, *risk-free*, taxa livre de risco em dólar):** retorno mensal do T-bill de 1 mês, título curto do Tesouro dos EUA, da biblioteca de Kenneth French, repartido pelos pregões do mês. Meses ainda não publicados usam o T-bill de 4 semanas do FRED, a base de dados do banco central dos EUA.
- **Fim da amostra:** as posições abertas em {data(a.fim)} foram vendidas naquele fechamento, com custo. São {len(adm)} saídas administrativas, identificadas no CSV.

**O que aconteceu com os sinais no teste final**

{ordens(TF)}

Os sinais do último pregão da amostra não viram ordem, porque a compra cairia no período seguinte. Por isso as somas ficam um pouco abaixo do total de sinais.

## Auditoria

- **Regras registradas antes:** o arquivo `config/protocolo.yaml` foi para o git no commit `e2da273`, antes de qualquer retorno, e o código recusa um arquivo diferente. O simulador só foi para o git depois da primeira execução (commit `fc2dd15`); nenhuma regra mudou entre um e outro.
- **Exemplos do protocolo:** os testes automáticos cobrem todos os casos pedidos e passaram antes da primeira execução das carteiras. Fechar em 100 não sinaliza, exatamente 2 milhões passam na regra B, mínima de 98 cancela o reteste, split de 2 para 1 é neutro e stop de 95 com abertura a 90 sai a 90.
- **Futuro alterado:** embaralhei todas as barras depois de {data(FU.corte.iloc[0])}. Sinais, ordens e patrimônio até essa data ficaram idênticos nas seis regras.
- **Contabilidade:** refiz o patrimônio diário só com a lista de operações, proventos, juros e custos. A maior diferença foi menor que um centavo.
- **Estatística:** refiz a comparação principal só com os CSVs publicados, com outro código e outra semente de sorteio. As diferenças de Sharpe são as mesmas, e os p ajustados mudam no máximo {nu((IR.p_holm - IR.p_holm_refeito).abs().max(), 3)}.
- **Limites:** nunca houve mais de {int(RE.max_posicoes.max())} posições, caixa negativo ou duas posições na mesma empresa.
- **Conferência operação a operação:** cinco de cada regra, sorteadas e refeitas a partir dos arquivos brutos por um código separado. As {len(AU)} conferem.

{auditadas()}

## Limitações

- **Período curto e favorável:** o teste começa perto do fundo de outubro de 2022 e pega quase só mercado em alta. Não há crise longa na amostra.
- **Pouco poder estatístico:** o erro-padrão das diferenças de Sharpe vai de {nu(C.loc[TF].erro_padrao.min())} (regra C) a {nu(C.loc[TF].erro_padrao.max())} (regra D). Melhorias modestas passariam despercebidas.
- **Execução simplificada:** ordens na abertura com frações de ação, sem impacto além do custo fixo.
- **Resistência sem ajuste por proventos:** os sinais corrigem desdobramentos, como pede o protocolo, mas não a queda do preço na data ex de dividendos e cisões.
- **Fim de negociação:** quem para de negociar recebe o último fechamento. Isso ocorreu em {len(term)} operações das carteiras principais, quase sempre por aquisição, com resultado entre {pc(term.min())} e {pc(term.max(), sinal=True)}.
- **Classificação do fornecedor:** alguns fundos de crédito, parcerias e empresas sem operação própria que entregam 10-K são tratados como ação ordinária e ficaram no universo.
- **Fatores:** a série publicada termina em outubro de 2026, então o alfa de 2026 não cobre novembro e dezembro.

**O que falta para completar o protocolo original:** barras diárias, barras de 30 minutos, cadastro histórico, desdobramentos e dividendos de março de 2009 a 28/12/2021. Com eles, o mesmo código preenche desenvolvimento, validação e o começo de 2022. Nenhum teste secundário ficou pendente no período coberto.

## Arquivos

{tab(["Conteúdo", "Onde está"], [["Regras congeladas", "`config/protocolo.yaml`"], ["Métricas, contrastes, referências e resultados por ano", "`resultados/principais/`"], ["Operações, com ativo, regra, datas, resistência, indicadores, preços, custos, tamanho e motivo de saída", "`resultados/principais/operacoes.csv`"], ["Patrimônio diário", "`resultados/principais/patrimonio_diario.csv`"], ["Ordens enviadas e resumo das recusadas", "`resultados/principais/ordens_enviadas.csv` e `ordens_resumo.csv`"], ["Todos os sinais e todas as ordens", "`resultados/volumosos/`, fora do repositório por conter dados do fornecedor em massa"], ["Custos", "`resultados/custos/`"], ["Estudo de eventos", "`resultados/eventos/`"], ["Stops, risco, intradiário e regimes", "`resultados/secundarios/`"], ["Checagens posteriores", "`resultados/robustez/`"], ["Conferências", "`resultados/auditoria/`"], ["Registro de qualidade dos dados", "`resultados/qualidade/`"], ["Versões das dependências", "`requirements.txt`"]], esq=2)}

Para refazer: `./rodar.sh dados`, `./rodar.sh testes` e `./rodar.sh analise`. O `README.md` explica cada etapa.

## Fontes

**Séries:** [Massive](https://massive.com) · [Biblioteca de dados de Kenneth French](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) · [VIX, na CBOE](https://www.cboe.com/tradable_products/vix/vix_historical_data/) · [T-bill de 4 semanas, no FRED](https://fred.stlouisfed.org/series/DTB4WK)

**Eventos corporativos conferidos à mão:**

- Honeywell, cisão e grupamento: [comunicado](https://www.honeywell.com/us/en/press/2026/06/honeywell-board-of-directors-sets-record-date-and-announces-expected-timing-for-spin-off-of-honeywell-aerospace-and-honeywell-reverse-stock-split) e [aviso da Nasdaq](https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-399)
- [MSG Rangers](https://www.financialcontent.com/article/bizwire-2026-10-27-msg-rangers-becomes-new-public-company)
- [S&P Global e Mobility Global](https://press.spglobal.com/2026-07-01-S-P-GLOBAL-INC-COMPLETES-SEPARATION-OF-MOBILITY-GLOBAL-INC)
- [BD e Waters](https://www.barchart.com/story/news/106491/bd-completes-combination-of-biosciences-diagnostic-solutions-business-with-waters-corporation)
- [Lennar e Millrose](https://investors.lennar.com/press-releases/2025/01-10-2025-230022870)
- [Select Medical e Concentra](https://www.sec.gov/Archives/edgar/data/1320414/000110465924120386/tm2428815d1_ex99-1.htm)
- [Apollo Commercial, distribuição de liquidação](https://finviz.com/news/400834/apollo-commercial-real-estate-finance-inc-declares-initial-cash-liquidating-distribution)
- Liberty Media: [comunicado](https://www.sec.gov/Archives/edgar/data/1560385/000110465923082079/tm2320270d4_ex99-1.htm) e [relatório trimestral](https://www.sec.gov/Archives/edgar/data/1560385/000155837023013372/lmca-20230630x10q.htm). A proporção de 0,0428 está na fonte; as de 0,25 e 0,028 foram deduzidas do preço.

---

Estudo com dados históricos, sem recomendação de investimento.
"""
    secoes = [x for x in re.findall(r"^## (.+)$", md, flags=re.M) if x != "Conclusão"]
    return md.replace("@@INDICE@@", "**Neste relatório:** " + " · ".join(f"[{x}](#{slugify_unicode(x, '-')})" for x in secoes))


CSS = """
:root{color-scheme:light}
body{font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;color:#191919;background:#fff;margin:0}
main{display:grid;grid-template-columns:minmax(20px,1fr) minmax(0,860px) minmax(20px,1fr);padding:32px 0 64px}
main>*{grid-column:2;min-width:0}
main>p{margin:0 0 1em}
main>ul{margin:0 0 1.2em;padding-left:1.4em}
li>ul{padding-left:1.4em}
h1{font-size:1.8rem;line-height:1.25;margin:0 0 .6em}
h2{font-size:1.35rem;margin:1.6em 0 .7em;padding-top:1em;border-top:1px solid #e7e7e7}
h3{font-size:1.08rem;margin:1em 0 .6em}
img{max-width:100%;height:auto;display:block;margin:.4em 0 1em}
main>.tabela{grid-column:1/-1;justify-self:center;box-sizing:border-box;padding:0 20px;min-width:min(900px,100%);max-width:min(1320px,100%);overflow-x:auto;margin:.2em 0 1.6em}
table{border-collapse:collapse;font-size:.84rem;line-height:1.35;font-variant-numeric:tabular-nums;min-width:100%}
th,td{padding:.45em .7em;border-bottom:1px solid #e7e7e7;vertical-align:top;text-align:left}
td[style*="right"]{white-space:nowrap}
th{color:#666;font-weight:600;vertical-align:bottom;border-bottom:1px solid #c2c2c2}
td:first-child,th:first-child{padding-left:0}
code{font-size:.9em;background:#f5f5f5;padding:.1em .3em;border-radius:3px;overflow-wrap:anywhere}
a{color:#1b64be;overflow-wrap:anywhere}
hr{border:0;border-top:1px solid #e7e7e7;margin:2.4em 0 1em}
"""


def html(md: str) -> str:
    corpo = markdown.markdown(md, extensions=["tables", "sane_lists", "toc"], extension_configs={"toc": {"slugify": slugify_unicode}})
    corpo = corpo.replace("<table>", '<div class="tabela"><table>').replace("</table>", "</table></div>")

    def embute(m: re.Match) -> str:
        b = base64.b64encode((RELATORIO / m[1]).read_bytes()).decode()
        return f'src="data:image/png;base64,{b}"'
    corpo = re.sub(r'src="(figuras/[^"]+)"', embute, corpo)
    titulo = md.splitlines()[0].lstrip("# ")
    return (f'<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f"<title>{titulo}</title>\n<style>{CSS}</style>\n</head>\n<body>\n<main>\n{corpo}\n</main>\n</body>\n</html>\n")


def main() -> None:
    RELATORIO.mkdir(parents=True, exist_ok=True)
    md = texto()
    assert not re.search(r"\bnan\b|\bNone\b", md)
    (RELATORIO / "relatorio.md").write_text(md, encoding="utf-8")
    (RELATORIO / "relatorio.html").write_text(html(md), encoding="utf-8")
    print("palavras:", len(md.split()), "| figuras ausentes:", [f for f in re.findall(r"\]\((figuras/[^)]+)\)", md) if not (RELATORIO / f).exists()], "|", RAIZ.name)


if __name__ == "__main__":
    main()
