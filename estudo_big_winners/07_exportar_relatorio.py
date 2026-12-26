"""Passo 7: dados que alimentam a página do relatório.

Cada arquivo leva junto o trecho de código que calculou os números, para que qualquer leitor possa conferir.
Percentuais saem já em pontos (9,3 = 9,3%), com o arredondamento que a página mostra.
"""
from __future__ import annotations

import importlib
import inspect
import json
import re
from pathlib import Path

import pandas as pd

from comum import RESULTADOS

T = importlib.import_module("06_testar")
FONTE = ("Balanços: SEC, Financial Statement Data Sets (2017 a set/2026). Preços, dividendos e desdobramentos: "
         "Massive (dez/2021 a dez/2026) e DoltHub post-no-preference/stocks (2018 a dez/2021).")
SITUACOES = {
    "virou prejuízo": "Virou prejuízo", "prejuízo maior ou igual": "Prejuízo aumentou", "prejuízo menor": "Prejuízo diminuiu",
    "virou lucro": "Saiu do prejuízo para o lucro", "lucro caiu": "Lucro caiu", "lucro subiu até 25%": "Lucro subiu até 25%",
    "lucro subiu 25% a 100%": "Lucro subiu de 25% a 100%", "lucro mais que dobrou": "Lucro mais que dobrou"}
LUCRO_CURTO = {
    "virou prejuízo": "virou prejuízo", "prejuízo maior ou igual": "prejuízo maior", "prejuízo menor": "prejuízo menor", "virou lucro": "saiu do prejuízo",
    "lucro caiu": "caiu", "lucro subiu até 25%": "até +25%", "lucro subiu 25% a 100%": "+25% a +100%", "lucro mais que dobrou": "mais que dobrou"}
LUCROS = {k: "No prejuízo" if k in T.ORDEM_LUCRO[:3] else v for k, v in SITUACOES.items()}
RECEITAS = {"caiu": "Receita caiu", "0 a 10%": "Subiu até 10%", "10 a 25%": "Subiu de 10% a 25%", "25 a 50%": "Subiu de 25% a 50%",
            "50 a 100%": "Subiu de 50% a 100%", "mais de 100%": "Mais que dobrou"}
PRAZOS = {"60 pregões": "60", "90 pregões": "90", "12 meses": "12m"}


def pct(v, casas=1):
    return None if v is None or pd.isna(v) else round(100 * float(v), casas) + 0.0


# o que sobra no fim do nome oficial e não ajuda a reconhecer a empresa: tipo de ação e forma jurídica
TIPO_DE_ACAO = re.compile(r"[\s,]+(((class|cl|series) [a-z0-9]\b|(voting |subordinate voting |ordinary |common |paired |registered )+(stock|shares?|units?)|american depositary|limited partnership units?).*"
                          r"|new|common|\((the|new|delaware|de|nevada|holding company|holdings?)\))$|/[a-z]{2,3}$", re.I)
FORMA_JURIDICA = re.compile(r"[\s,&]+(public|incorporated|inc|corporation|corp|company|co|plc|limited|ltd|llc|l\.?p|n\.?v|s\.?a|s\.?e|ag|holdings?|pbc|usa)[.,]*$", re.I)
COMUNS = {"AIR", "ALL", "BAY", "BIG", "GAS", "NEW", "OIL", "RED", "SEA", "SUN"}  # palavras curtas que não são siglas
MINUSCULAS = {"of", "and", "for", "the", "in", "by"}
CORRIGIDOS = {  # nomes que o cadastro traz com erro de digitação ou sem as maiúsculas da marca
    "Eton Pharmaceutcials": "Eton Pharmaceuticals", "Commault Systems": "Commvault Systems", "Matsons": "Matson", "NetFlix": "Netflix", "Nvidia": "NVIDIA",
    "Applovin": "AppLovin", "Cbre Group": "CBRE Group", "G-Iii Apparel Group": "G-III Apparel Group", "Polyone": "PolyOne", "Hubspot": "HubSpot",
    "Cleanspark": "CleanSpark", "Ringcentral": "RingCentral", "Pultegroup": "PulteGroup", "Epam Systems": "EPAM Systems", "Aecom": "AECOM", "Oneok": "ONEOK",
    "Aaon": "AAON", "Imax": "IMAX", "Icad": "iCAD", "Timkensteel": "TimkenSteel", "Skywest": "SkyWest", "Seaworld Entertainment": "SeaWorld Entertainment",
    "Corelogic": "CoreLogic", "Dillards": "Dillard's", "Victorias Secret": "Victoria's Secret", "News": "News Corp", "Freedom": "Freedom Holding", "PROG": "PROG Holdings",
    "Ii-Vi": "II-VI", "Hollyfrontier": "HollyFrontier", "Maxlinear": "MaxLinear", "Neophotonics": "NeoPhotonics", "Cohen": "Cohen & Company",
    "Allscripts-Misys Healthcare Solution": "Allscripts Healthcare Solutions"}


def nome_curto(nome: str) -> str:
    """Stitch Fix, Inc. Class A Common Stock -> Stitch Fix; MGM RESORTS INTERNATIONAL -> MGM Resorts International"""
    def palavra(p: str) -> str:
        if p.lower() in MINUSCULAS:
            return p.lower()
        letras = re.sub("[^A-Z]", "", p)
        sigla = p not in COMUNS and (len(letras) <= 3 or not re.search("[AEIOUY]", p))
        return p if sigla else "-".join(k.capitalize() for k in p.split("-"))
    n = re.sub(r"[\s\ufffd]+", " ", re.sub(r"\bInc\.(?=\S)", "Inc. ", nome)).strip()
    while (m := TIPO_DE_ACAO.sub("", n)) != n and m:
        n = m
    if n == n.upper():  # nome que veio todo em maiúsculas: só as siglas continuam assim
        n = " ".join(palavra(p) for p in n.split())
    while (m := FORMA_JURIDICA.sub("", n)) != n and m:
        n = m
    n = re.sub(r"^the ", "", n, flags=re.I).strip(" ,&")
    return CORRIGIDOS.get(n, n[:1].upper() + n[1:] if n[:4].islower() and " " not in n else n)


def linha(nome: str, g: dict, **extra) -> dict:
    return {**extra, "nome": nome, "dobrou": pct(g["ganhou"]), "dobrou_min": pct(g["ganhou_min"]), "dobrou_max": pct(g["ganhou_max"]),
            "caiu50": pct(g["perdeu"]), "caiu50_min": pct(g["perdeu_min"]), "caiu50_max": pct(g["perdeu_max"]),
            "retorno_medio": pct(g["media"]), "retorno_mediano": pct(g["mediana"]), "excesso": pct(g["excesso"]),
            "excesso_min": pct(g["excesso_min"]), "excesso_max": pct(g["excesso_max"]), "observacoes": g["empresa_mes"], "empresas": g["empresas"]}


def montar(o: dict) -> dict[str, tuple[list[dict], list]]:
    a, c, p = o["amostra"], o["carteiras"], o["pareado_por_volatilidade"]
    g = {x["faixa"]: x for x in o["grupo"]}
    crit = g[T.GRUPOS[0]]
    sin = o["sinais_por_mes"]
    pico = max(sin, key=lambda k: sin[k]["n"])
    rob = {r["cenario"]: r for r in o["robustez"]}
    resumo = {
        "observacoes": a["empresa_mes"], "empresas": a["empresas"], "balancos": a["balancos"], "meses": a["meses"],
        "acoes_por_mes": round(a["acoes_por_mes"]), "saiu_da_bolsa": pct(a["saiu_da_bolsa"]),
        "todas_dobrou": pct(a["base_ganhou"]), "todas_caiu50": pct(a["base_perdeu"]), "todas_retorno": pct(a["base_ret"]),
        "criterio_dobrou": pct(crit["ganhou"]), "criterio_nao_dobrou": pct(1 - crit["ganhou"]), "criterio_caiu50": pct(crit["perdeu"]),
        "criterio_retorno": pct(crit["media"]), "criterio_mediano": pct(crit["mediana"]), "excesso": pct(crit["excesso"]),
        "excesso_min": pct(crit["excesso_min"]), "excesso_max": pct(crit["excesso_max"]),
        "chance_relativa": round(crit["ganhou"] / a["base_ganhou"], 1), "so_receita_caiu50": pct(g[T.GRUPOS[1]]["perdeu"]),
        "so_receita_dobrou": pct(g[T.GRUPOS[1]]["ganhou"]), "criterio_empresas": crit["empresas"], "criterio_empresas_dobraram": crit["empresas_que_dobraram"],
        "correlacao_receita": round(o["correlacao"]["cresc_receita_q"]["media"], 2), "correlacao_lucro": round(o["correlacao"]["sim_lucro_q"]["media"], 2),
        "placebo_sorteios": o["placebo"]["excesso"]["sorteios"], "placebo_maior": pct(o["placebo"]["excesso"]["maior_do_acaso"]),
        "vol_excesso": pct(p["receita e lucro | excesso"]["media"]), "vol_dobrou": pct(p["receita e lucro | ganhou"]["media"]),
        "vol_calmas_dobrou": pct(o["volatilidade_tercos"][0]["ganhou"]), "vol_agitadas_dobrou": pct(o["volatilidade_tercos"][2]["ganhou"]),
        "vol_calmas_caiu50": pct(o["volatilidade_tercos"][0]["perdeu"]), "vol_agitadas_caiu50": pct(o["volatilidade_tercos"][2]["perdeu"]),
        "sp500_retorno": pct(o["criterio_menos_sp500"]["media_sp500"]), "sp500_diferenca": pct(o["criterio_menos_sp500"]["media"]),
        "sp500_p": pct(o["criterio_menos_sp500"]["p"], 0),
        "carteira_criterio_ano": pct(c[T.GRUPOS[0]]["retorno_anual"]), "carteira_media_ano": pct(c["ação média"]["retorno_anual"]),
        "carteira_sp500_ano": pct(c["S&P 500"]["retorno_anual"]), "carteira_criterio_queda": pct(-c[T.GRUPOS[0]]["pior_queda"]),
        "carteira_sp500_queda": pct(-c["S&P 500"]["pior_queda"]), "carteira_sp500_p": pct(c["receita e lucro menos S&P 500"]["p"], 0),
        "carteira_media_p": pct(c["receita e lucro menos ação média"]["p"]),
        "primeira_metade": pct(rob["1ª metade (jun/2019 a ago/2022)"]["excesso"]), "segunda_metade": pct(rob["2ª metade (set/2022 a nov/2025)"]["excesso"]),
        "sem_ia": pct(rob["Sem 2024 e 2025 (boom de IA)"]["excesso"]), "doze_meses": pct(rob["Crescimento em 12 meses, não no trimestre"]["excesso"]),
        "sinais_media": round(sum(v["n"] for v in sin.values()) / len(sin)), "sinais_pico": sin[pico]["n"], "sinais_pico_mes": pico, "pico_queda_media": pct(-sin[pico]["ret_medio_todas"]),
        "sem_mes_criterio": pct(o["sem_separar_por_mes"]["criterio"]["ret"]), "sem_mes_todas": pct(o["sem_separar_por_mes"]["todas"]["ret"]),
        "vencedoras_prejuizo": pct(o["visao_inversa"]["vencedoras_com_prejuizo"], 0), "todas_prejuizo": pct(o["visao_inversa"]["todas_com_prejuizo"], 0),
        "vencedoras_criterio": pct(o["visao_inversa"]["vencedoras_no_criterio"], 0),
        "auc_crescimento": pct(o["fora_da_amostra"]["ganhou | só crescimento"]["auc"], 0), "auc_risco": pct(o["fora_da_amostra"]["ganhou | só risco"]["auc"], 0),
        "empresas_dobraram": o["dobraram"]["12 meses"]["empresas"], "dobrou_em_algum_momento": pct(o["dobraram"]["em algum momento dos 12 meses"]["ganhou"]),
        "empresas_em_algum_momento": o["dobraram"]["em algum momento dos 12 meses"]["empresas"],
        "versoes": len(rob), "versoes_incertas": sum(pct(r["min"]) <= 0 for r in rob.values()),
        "auc_tudo": pct(o["fora_da_amostra"]["ganhou | crescimento + risco"]["auc"], 0)}
    todas = {"nome": "Ação média (todas)", "regra": "todas as ações da amostra", "dobrou": pct(a["base_ganhou"]), "caiu50": pct(a["base_perdeu"]),
             "retorno_medio": pct(a["base_ret"]), "excesso": 0.0, "observacoes": a["empresa_mes"], "empresas": a["empresas"]}
    nomes = [("Receita e lucro cresceram", "receita +25% ou mais e lucro +25% ou mais (ou saiu do prejuízo)"), ("Só a receita cresceu", "receita +25% ou mais, lucro não acompanhou"),
             ("Só o lucro cresceu", "lucro +25% ou mais (ou saiu do prejuízo), receita abaixo de +25%"), ("Nenhum dos dois", "receita e lucro abaixo de +25%")]
    grupos = [linha(n, g[k], regra=r) for k, (n, r) in zip(T.GRUPOS, nomes)] + [todas]
    faixas = [linha(RECEITAS[f["faixa"]], f, medida="receita") for f in o["faixa_receita"]]
    faixas += [linha(SITUACOES[f["faixa"]], f, medida="lucro") for f in o["faixa_lucro"]]

    cod = {"qualquer": "qualquer", "todas": "todas", "até US$ 2 bi": "menores", "acima de US$ 2 bi": "maiores"}
    lim = lambda v: cod.get(v, str(v).rstrip("%"))  # noqa: E731
    te = pd.read_csv(RESULTADOS / "testador.csv", dtype={"receita_min": str, "lucro_min": str})
    testador = []
    for r in te.itertuples():
        d = {"id": f"{cod[r.tamanho]}-{lim(r.receita_min)}-{lim(r.lucro_min)}-{'sim' if r.virada == 'sim' else 'nao'}",
             "observacoes": r.observacoes, "empresas": r.empresas, "acoes_por_mes": round(r.acoes_por_mes), "meses": r.meses}
        d |= {k: pct(getattr(r, k)) for k, _, _ in T.DESFECHOS}
        d |= {k: pct(getattr(r, k)) for k in ("retorno_medio", "retorno_mediano", "excesso", "excesso_min", "excesso_max")}
        d["p"] = pct(r.p)
        d |= {f"a{a_}": pct(getattr(r, f"ano_{a_}")) for a_ in range(2019, 2026)}
        testador.append(d)

    ano_todas = {}
    x = pd.read_parquet(T.DADOS / "amostra.parquet", columns=["data", "grupo", "ganhou"])
    for quem, m in (("criterio", x["grupo"] == T.GRUPOS[0]), ("todas", x["ganhou"].notna())):
        s = T.por_mes(x, m, "ganhou")
        ano_todas[quem] = s.groupby(s.index.year).mean()
    anos = [{"ano": str(k), "excesso": pct(v), "sobre_sp500": pct(o["criterio_menos_sp500"]["por_ano"][k]),
             "dobrou_criterio": pct(ano_todas["criterio"][int(k)]), "dobrou_todas": pct(ano_todas["todas"][int(k)])}
            for k, v in o["excesso_por_ano"][T.GRUPOS[0]].items()]
    robustez = [{"tipo": r["tipo"], "cenario": r["cenario"], "excesso": pct(r["excesso"]), "min": pct(r["min"]), "max": pct(r["max"]), "p": pct(r["p"]),
                 "anos_positivos": r["anos_positivos"], "anos": r["anos"], "observacoes": r["empresa_mes"]} for r in o["robustez"]]
    S = pd.read_csv(RESULTADOS / "carteiras_mensais.csv", parse_dates=["mes"]).set_index("mes")
    q = (1 + S).cumprod()
    carteiras = [{"mes": "2019-06", "criterio": 1.0, "media": 1.0, "sp500": 1.0}] + [
        {"mes": f"{d:%Y-%m}", "criterio": round(v[T.GRUPOS[0]], 2), "media": round(v["ação média"], 2), "sp500": round(v["S&P 500"], 2)} for d, v in q.iterrows()]
    ex = pd.read_csv(RESULTADOS / "exemplos.csv").groupby("tipo", sort=False).head(6)
    exemplos = [{"id": f"{r.ticker}-{r.data[:7]}", "tipo": r.tipo, "ticker": r.ticker, "empresa": nome_curto(r.name), "mes": r.data[:7], "receita": pct(r.cresc_receita_q, 0),
                 "lucro": LUCRO_CURTO[r.situacao_lucro_q], "retorno": pct(r.ret, 0)} for r in ex.itertuples()]
    prazos = [{"id": PRAZOS[k], "empresas": v["empresas"], "dobrou": pct(v["ganhou"]), "caiu50": pct(v["perdeu"]), "no_criterio": v["no_criterio"],
               "em_2020": v["por_ano"]["2020"], "ainda_o_dobro_em_12m": pct(v["ainda_o_dobro_em_12m"], 0)} for k, v in o["dobraram"].items() if k in PRAZOS]
    li = pd.read_csv(RESULTADOS / "dobraram.csv")
    lista = [{"id": f"{PRAZOS[r.prazo]}-{r.ticker}-{r.data[:7]}", "prazo": PRAZOS[r.prazo], "ticker": r.ticker, "ticker_depois": None if pd.isna(r.ticker_depois) else r.ticker_depois,
              "empresa": nome_curto(r.name), "mes": r.data[:7], "receita": pct(r.cresc_receita_q, 0), "lucro": pct(r.cresc_lucro_q, 0) if r.situacao_lucro_q in T.ORDEM_LUCRO[4:] else None,
              "lucro_situacao": LUCRO_CURTO[r.situacao_lucro_q], "faixa_receita": RECEITAS[r.faixa_receita], "faixa_lucro": LUCROS[r.situacao_lucro_q],
              "criterio": r.passou_no_criterio, "alta": pct(r.alta, 0), "pregoes": int(r.pregoes_ate_dobrar)} for r in li.itertuples()]
    cr = pd.read_csv(RESULTADOS / "dobraram_por_faixa.csv")
    fr, fl = {"todas": "todas"} | RECEITAS, {"todas": "todas", T.PREJUIZO: "No prejuízo"} | LUCROS
    cruzadas = [{"id": f"{PRAZOS[r.prazo]}|{fr[r.faixa_receita]}|{fl[r.faixa_lucro]}", "prazo": PRAZOS[r.prazo], "receita": fr[r.faixa_receita], "lucro": fl[r.faixa_lucro],
                 "empresas": r.empresas_que_dobraram, "compras": r.compras, "dobrou": pct(r.ganhou), "caiu50": pct(r.perdeu)} for r in cr.itertuples()]
    carteira_n = [{"acoes": str(r["acoes_na_carteira"]), "criterio": pct(r["criterio_bate_a_media"], 0), "sorteio": pct(r["sorteio_geral_bate_a_media"], 0)} for r in o["sorteio_de_carteiras"]]
    t = T
    return {
        "resumo": ([resumo], [t.preparar, t.newey_west, t.ic95, t.placebo, t.pareado_por_volatilidade, t.fora_da_amostra]),
        "grupos": (grupos, [t.lucro_cresceu, t.preparar, t.tabela, t.ic95]), "faixas": (faixas, [t.preparar, t.tabela, t.ic95]),
        "testador": (testador, [t.lucro_cresceu, t.newey_west, t.ic95, t.grade_do_testador]), "anos": (anos, [t.medir, t.por_mes, t.indice_sp500]),
        "robustez": (robustez, [t.cenarios, t.rodar_cenario]), "carteiras": (carteiras, [t.carteiras_mes_a_mes, t.indice_sp500]),
        "exemplos": (exemplos, [t.exemplos]), "prazos": (prazos, [t.resumo_dos_prazos]), "dobraram": (lista, [t.dobraram]), "cruzadas": (cruzadas, [t.cruzar_faixas]),
        "carteira_n": (carteira_n, [t.sorteio_de_carteiras]), "funil": (o["funil"], [t.filtrar, t.funil])}


if __name__ == "__main__":
    destino = Path(T.DADOS) / "relatorio"
    destino.mkdir(parents=True, exist_ok=True)
    o = json.loads((RESULTADOS / "resumo.json").read_text())
    for nome, (linhas, funcoes) in montar(o).items():
        meta = [{"label": "Fonte", "value": FONTE},
                {"label": "06_testar.py", "value": "\n\n".join(inspect.getsource(f) for f in funcoes), "type": "code", "lang": "python"}]
        texto = json.dumps({"rows": linhas, "meta": meta}, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        (destino / f"{nome}.json").write_text(texto)
        print(f"{nome:11s} {len(linhas):4d} linhas {len(texto) / 1024:7.0f} KB")
